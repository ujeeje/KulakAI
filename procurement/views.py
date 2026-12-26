import datetime
from decimal import Decimal, InvalidOperation
import json
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from menu.models import Menu
from profiles.utils import get_manager_kitchen
from .models import ProcurementCycle, PurchaseOrder, SupplierOffer
from .services import (
    calculate_component_requirements,
    handle_backup_supplier_decision,
    handle_offer_timeout,
    initiate_sourcing_for_cycle,
    issue_purchase_orders_for_cycle,
    negotiate_offer_via_wa,
    recompute_cycle_allocations,
    record_po_receiving,
    simulate_all_pending_replies,
    simulate_offer_reply,
    swap_cycle_menu,
)


def _parse_dec(raw_val, default=None):
    if raw_val is None:
        return default
    txt = str(raw_val).strip().replace(" ", "")
    if not txt:
        return default
    if "," in txt and "." not in txt:
        txt = txt.replace(",", ".")
    elif "," in txt and "." in txt:
        txt = txt.replace(".", "").replace(",", ".")
    try:
        return Decimal(txt)
    except InvalidOperation:
        return default


STAGE_LABELS = [
    (1, "Input Menu & Stok"),
    (2, "Tanya Harga WA"),
    (3, "Persetujuan PO"),
    (4, "QC & Surat Jalan"),
    (5, "Selesai & Keuangan"),
]


@login_required
def procurement_view(request):
    """
    Menampilkan dasbor Pengadaan: daftar pengadaan dengan progress bar 5 tahap,
    tombol + Buat Pengadaan Baru, serta pintasan aksi yang menunggu Manajer (Auth: Manager).
    """
    kitchen = get_manager_kitchen(request.user)

    cycles = list(
        ProcurementCycle.objects.filter(kitchen=kitchen)
        .select_related("menu")
        .prefetch_related("purchase_orders", "purchase_orders__supplier", "offers")
        .order_by("-created_at")
    )

    for c in cycles:
        pos = list(c.purchase_orders.all())
        active_pos = [p for p in pos if p.status != PurchaseOrder.Status.CANCELLED]
        done_pos = [
            p
            for p in active_pos
            if p.status in (PurchaseOrder.Status.COMPLETED, PurchaseOrder.Status.COMPLETED_ADJUSTED)
        ]
        c.active_po_count = len(active_pos)
        c.done_po_count = len(done_pos)
        c.total_net_value = sum((p.net_amount for p in active_pos), Decimal("0.00"))
        c.pending_pos = [
            p
            for p in active_pos
            if p.status in (
                PurchaseOrder.Status.ISSUED,
                PurchaseOrder.Status.PENDING_BACKUP_APPROVAL,
                PurchaseOrder.Status.EMERGENCY_MANUAL,
            )
        ]

    approval_cycles = [
        c
        for c in cycles
        if c.status in (ProcurementCycle.Status.PENDING_PO_APPROVAL, ProcurementCycle.Status.NEEDS_DECISION)
    ]
    attention_pos = list(
        PurchaseOrder.objects.filter(
            cycle__kitchen=kitchen,
            status__in=[
                PurchaseOrder.Status.PENDING_BACKUP_APPROVAL,
                PurchaseOrder.Status.EMERGENCY_MANUAL,
                PurchaseOrder.Status.ISSUED,
            ],
        )
        .select_related("cycle", "cycle__menu", "supplier", "proposed_backup_supplier")
        .order_by("created_at")
    )

    return render(
        request,
        "procurement/procurement_dashboard.html",
        {
            "page_title": "Procurement",
            "page_subtitle": "Track active cycles from recipe requirements through WhatsApp sourcing and Surat Jalan sign-off.",
            "cycles": cycles,
            "approval_cycles": approval_cycles,
            "attention_pos": attention_pos,
            "stage_labels": STAGE_LABELS,
        },
    )


@login_required
def cycle_create(request):
    """
    Tahap 1 — Input menu, porsi, sisa stok, & pilihan jaringan/kontrak ->
    hitung kebutuhan bersih dari RecipeComponent & kirim tanya harga WA (Auth: Manager).
    """
    kitchen = get_manager_kitchen(request.user)
    active_menus = list(
        Menu.objects.filter(kitchen=kitchen, is_active=True).prefetch_related("components")
    )

    if not active_menus:
        messages.warning(request, "Tambahkan minimal 1 paket menu aktif terlebih dahulu sebelum membuat pengadaan.")
        return redirect("menu:menu_create")

    preselected_menu_id = request.GET.get("menu_id", "").strip()
    default_menu = active_menus[0]
    for m in active_menus:
        if str(m.id) == preselected_menu_id:
            default_menu = m
            break

    tomorrow = timezone.localdate() + datetime.timedelta(days=1)

    menus_payload = {}
    for m in active_menus:
        menus_payload[str(m.id)] = [
            {
                "id": str(c.id),
                "item_name": c.item_name,
                "quantity": float(c.quantity),
                "unit": c.unit,
                "max_unit_price": float(c.max_unit_price),
            }
            for c in m.components.all()
        ]

    if request.method == "POST":
        menu_id = request.POST.get("menu_id", "").strip()
        selected_menu = get_object_or_404(Menu, pk=menu_id, kitchen=kitchen)
        sourcing_mode = request.POST.get("sourcing_mode", ProcurementCycle.SourcingMode.NETWORK).upper()
        if sourcing_mode not in dict(ProcurementCycle.SourcingMode.choices):
            sourcing_mode = ProcurementCycle.SourcingMode.NETWORK

        raw_date = request.POST.get("target_date", "").strip()
        try:
            target_date = datetime.date.fromisoformat(raw_date)
        except ValueError:
            target_date = tomorrow

        try:
            portions = max(1, int(request.POST.get("portions", kitchen.daily_portion_capacity)))
        except ValueError:
            portions = kitchen.daily_portion_capacity

        stock_snapshot = {}
        for comp in selected_menu.components.all():
            raw_stock = request.POST.get(f"stock_{comp.id}", "0")
            dec_stock = _parse_dec(raw_stock, Decimal("0"))
            if dec_stock is None or dec_stock < 0:
                dec_stock = Decimal("0")
            stock_snapshot[str(comp.id)] = str(dec_stock)

        with transaction.atomic():
            cycle = ProcurementCycle.objects.create(
                kitchen=kitchen,
                menu=selected_menu,
                target_date=target_date,
                portions=portions,
                stock_snapshot=stock_snapshot,
                sourcing_mode=sourcing_mode,
                status=ProcurementCycle.Status.SOURCING,
            )
            sent_count = initiate_sourcing_for_cycle(cycle)

        if sent_count > 0:
            messages.success(
                request,
                f"Siklus pengadaan dibuat. {sent_count} pesan tanya harga & stok telah dikirim via WhatsApp resmi dapur.",
            )
        else:
            messages.info(request, "Seluruh kebutuhan bahan sudah tercukupi oleh sisa stok gudang.")
        return redirect("procurement:cycle_detail", cycle_id=cycle.id)

    return render(
        request,
        "procurement/cycle_form.html",
        {
            "page_title": "New Procurement Cycle",
            "page_subtitle": "Select a menu package, target portions, and current stock to compute net buying volume.",
            "kitchen": kitchen,
            "menus": active_menus,
            "default_menu": default_menu,
            "default_date": tomorrow.isoformat(),
            "menus_json": json.dumps(menus_payload),
            "stage_labels": STAGE_LABELS,
        },
    )


@login_required
def cycle_detail(request, cycle_id):
    """
    Tahap 2 & 3 — Menampilkan progress bar 5 tahap, status tanya harga WA,
    perbandingan harga/reputasi/anggaran (termasuk Split-PO), dan panel persetujuan PO (Auth: Manager).
    """
    kitchen = get_manager_kitchen(request.user)
    cycle = get_object_or_404(
        ProcurementCycle.objects.select_related("menu", "kitchen"),
        pk=cycle_id,
        kitchen=kitchen,
    )

    requirements = calculate_component_requirements(cycle)
    all_offers = list(
        cycle.offers.select_related("supplier", "recipe_component").order_by(
            "-status", "effective_unit_price", "-supplier__reputation_score"
        )
    )

    component_groups = []
    waiting_count = 0
    selected_offers = []
    total_recommended_gross = Decimal("0.00")
    total_max_budget = Decimal("0.00")

    for req in requirements:
        comp = req["component"]
        comp_offers = [o for o in all_offers if o.recipe_component_id == comp.id]
        for o in comp_offers:
            if o.status == SupplierOffer.Status.WAITING_REPLY:
                waiting_count += 1
            if o.status == SupplierOffer.Status.SELECTED and o.allocated_qty > 0:
                selected_offers.append(o)
                total_recommended_gross += o.allocated_subtotal

        allocated_sum = sum(
            (o.allocated_qty for o in comp_offers if o.status == SupplierOffer.Status.SELECTED),
            Decimal("0.000"),
        )
        is_split = sum(1 for o in comp_offers if o.status == SupplierOffer.Status.SELECTED and o.allocated_qty > 0) > 1
        total_max_budget += req["max_budget"]

        component_groups.append(
            {
                **req,
                "offers": comp_offers,
                "allocated_sum": allocated_sum,
                "shortfall_qty": max(Decimal("0.000"), req["net_qty"] - allocated_sum),
                "is_split": is_split,
            }
        )

    purchase_orders = list(
        cycle.purchase_orders.select_related("supplier", "proposed_backup_supplier").order_by("created_at")
    )
    other_menus = list(
        Menu.objects.filter(kitchen=kitchen, is_active=True).exclude(pk=cycle.menu_id)
    )

    estimated_savings = max(Decimal("0.00"), total_max_budget - total_recommended_gross)

    return render(
        request,
        "procurement/cycle_detail.html",
        {
            "page_title": cycle.menu.menu_name,
            "page_subtitle": f"{cycle.portions} portions · Delivery {cycle.target_date.strftime('%d %b %Y')} · {cycle.sourcing_mode.title()} sourcing",
            "cycle": cycle,
            "component_groups": component_groups,
            "waiting_count": waiting_count,
            "selected_offers": selected_offers,
            "total_recommended_gross": total_recommended_gross,
            "total_max_budget": total_max_budget,
            "estimated_savings": estimated_savings,
            "purchase_orders": purchase_orders,
            "other_menus": other_menus,
            "stage_labels": STAGE_LABELS,
        },
    )


@login_required
def offer_action(request, cycle_id):
    """
    Tahap 2 — Aksi simulasi balasan WA pemasok, timeout (alihkan ke pemasok lain),
    nego ulang via WA, ganti menu, atau batalkan siklus (Auth: Manager).
    """
    if request.method != "POST":
        return redirect("procurement:cycle_detail", cycle_id=cycle_id)

    kitchen = get_manager_kitchen(request.user)
    cycle = get_object_or_404(ProcurementCycle, pk=cycle_id, kitchen=kitchen)
    action = request.POST.get("action", "").strip()

    if cycle.status in (
        ProcurementCycle.Status.PO_ISSUED,
        ProcurementCycle.Status.COMPLETED,
        ProcurementCycle.Status.CANCELLED,
    ):
        messages.warning(request, "Siklus sudah melewati tahap penawaran WA.")
        return redirect("procurement:cycle_detail", cycle_id=cycle.id)

    if action == "simulate_all":
        demo_split = request.POST.get("demo_split", "1") == "1"
        simulate_all_pending_replies(cycle, demo_split=demo_split)
        messages.success(
            request,
            "Balasan WhatsApp pemasok diterima dan alokasi rekomendasi (termasuk Split-PO bila stok terbagi) berhasil disusun.",
        )

    elif action == "reply_single":
        offer_id = request.POST.get("offer_id", "")
        offer = get_object_or_404(SupplierOffer, pk=offer_id, cycle=cycle)
        avail = _parse_dec(request.POST.get("available_qty"), offer.requested_qty)
        u_price = _parse_dec(request.POST.get("unit_price"), offer.recipe_component.max_unit_price)
        ship = _parse_dec(request.POST.get("shipping_fee"), Decimal("0"))
        if avail is None or avail <= 0 or u_price is None or u_price <= 0:
            messages.error(request, "Stok tersedia dan harga satuan harus lebih dari 0.")
        else:
            simulate_offer_reply(offer, available_qty=avail, unit_price=u_price, shipping_fee=ship)
            messages.success(request, f"Balasan WA dari {offer.supplier.supplier_name} tercatat.")

    elif action == "timeout":
        offer_id = request.POST.get("offer_id", "")
        offer = get_object_or_404(SupplierOffer, pk=offer_id, cycle=cycle)
        replacement = handle_offer_timeout(offer)
        if replacement:
            messages.warning(
                request,
                f"Sesi WA {offer.supplier.supplier_name} ditandai lewat batas waktu dan otomatis dialihkan ke {replacement.supplier.supplier_name}.",
            )
        else:
            messages.warning(
                request,
                f"Sesi WA {offer.supplier.supplier_name} ditandai lewat batas waktu (seluruh kandidat pemasok komoditas ini sudah dihubungi).",
            )

    elif action == "negotiate":
        offer_id = request.POST.get("offer_id", "")
        offer = get_object_or_404(SupplierOffer, pk=offer_id, cycle=cycle)
        default_target = (offer.recipe_component.max_unit_price * Decimal("0.95")).quantize(Decimal("100"))
        target_price = _parse_dec(request.POST.get("target_price"), default_target)
        if target_price is None or target_price <= 0:
            messages.error(request, "Target harga nego tidak valid.")
        else:
            negotiate_offer_via_wa(offer, target_price)
            messages.success(
                request,
                f"Nego ulang via WA dengan {offer.supplier.supplier_name} selesai; harga diperbarui menjadi Rp {int(offer.unit_price):,}".replace(",", "."),
            )

    elif action == "force_review":
        if cycle.offers.filter(status=SupplierOffer.Status.SELECTED, allocated_qty__gt=0).exists():
            cycle.status = ProcurementCycle.Status.PENDING_PO_APPROVAL
            cycle.save(update_fields=["status"])
            messages.info(request, "Penawaran diajukan ke panel Persetujuan Pesanan (PO) Tahap 3.")
        else:
            messages.error(request, "Belum ada penawaran pemasok yang dapat dialokasikan.")

    elif action == "change_menu":
        new_menu_id = request.POST.get("new_menu_id", "")
        new_menu = get_object_or_404(Menu, pk=new_menu_id, kitchen=kitchen)
        swap_cycle_menu(cycle, new_menu)
        messages.success(
            request,
            f"Paket menu siklus diganti ke '{new_menu.menu_name}'. Kebutuhan bersih telah dihitung ulang dan tanya harga WA baru dikirim.",
        )

    elif action == "cancel_cycle":
        cycle.status = ProcurementCycle.Status.CANCELLED
        cycle.save(update_fields=["status"])
        messages.warning(request, "Siklus pengadaan telah dibatalkan oleh Manajer.")

    else:
        recompute_cycle_allocations(cycle)

    return redirect("procurement:cycle_detail", cycle_id=cycle.id)


@login_required
def po_approve(request, cycle_id):
    """
    Tahap 3 — Menyetujui rekomendasi PO (terbitkan & kirim PO resmi ke WA pemasok -> Tahap 4)
    atau menolak (kembali ke Tahap 2) (Auth: Manager).
    """
    if request.method != "POST":
        return redirect("procurement:cycle_detail", cycle_id=cycle_id)

    kitchen = get_manager_kitchen(request.user)
    cycle = get_object_or_404(ProcurementCycle, pk=cycle_id, kitchen=kitchen)
    decision = request.POST.get("decision", "approve").strip()

    if decision == "reject":
        cycle.status = ProcurementCycle.Status.NEEDS_DECISION
        cycle.save(update_fields=["status"])
        messages.warning(
            request,
            "Rekomendasi PO ditolak. Silakan lakukan Nego Ulang via WA, Ganti Paket Menu, atau Batalkan pengadaan.",
        )
        return redirect("procurement:cycle_detail", cycle_id=cycle.id)

    if cycle.purchase_orders.exists():
        messages.info(request, "Pesanan (PO) untuk siklus ini sudah diterbitkan.")
        return redirect("procurement:cycle_detail", cycle_id=cycle.id)

    created_pos = issue_purchase_orders_for_cycle(cycle)
    if not created_pos:
        messages.error(request, "Tidak ada alokasi penawaran aktif untuk diterbitkan menjadi PO.")
        return redirect("procurement:cycle_detail", cycle_id=cycle.id)

    messages.success(
        request,
        f"Disetujui Manajer: {len(created_pos)} Purchase Order resmi berhasil diterbitkan dan dikirim ke WhatsApp pemasok.",
    )
    if len(created_pos) == 1:
        return redirect("procurement:po_detail", po_id=created_pos[0].id)
    return redirect("procurement:cycle_detail", cycle_id=cycle.id)


@login_required
def po_detail(request, po_id):
    """
    Tahap 4 & 5 — Menampilkan progress bar 5 tahap, detail PO, form pencatatan hasil Surat Jalan,
    panel persetujuan pemasok cadangan, serta ringkasan selesai + tautan ke finance (Auth: Manager).
    """
    kitchen = get_manager_kitchen(request.user)
    po = get_object_or_404(
        PurchaseOrder.objects.select_related(
            "cycle", "cycle__menu", "supplier", "proposed_backup_supplier", "recipe_component"
        ),
        pk=po_id,
        cycle__kitchen=kitchen,
    )
    sibling_pos = list(
        po.cycle.purchase_orders.select_related("supplier").order_by("created_at")
    )
    linked_invoice = po.invoices.first()

    return render(
        request,
        "procurement/po_detail.html",
        {
            "page_title": f"{po.po_number} · {po.item_name}",
            "page_subtitle": f"{po.supplier.supplier_name} · {po.cycle.menu.menu_name} ({po.cycle.target_date.strftime('%d %b %Y')})",
            "po": po,
            "cycle": po.cycle,
            "sibling_pos": sibling_pos,
            "linked_invoice": linked_invoice,
            "stage_labels": STAGE_LABELS,
        },
    )


@login_required
def po_receive(request, po_id):
    """
    Tahap 4 -> 5 — Mencatat hasil Surat Jalan (COMPLETED, COMPLETED_ADJUSTED, atau ditolak ->
    PENDING_BACKUP_APPROVAL / EMERGENCY_MANUAL), memperbarui skor reputasi, mencari cadangan,
    dan otomatis membuat Invoice di finance saat selesai (Auth: Manager).
    """
    if request.method != "POST":
        return redirect("procurement:po_detail", po_id=po_id)

    kitchen = get_manager_kitchen(request.user)
    po = get_object_or_404(
        PurchaseOrder.objects.select_related("cycle", "cycle__kitchen", "supplier"),
        pk=po_id,
        cycle__kitchen=kitchen,
    )

    if po.status != PurchaseOrder.Status.ISSUED:
        messages.warning(request, "Status Surat Jalan untuk PO ini sudah pernah dicatat.")
        return redirect("procurement:po_detail", po_id=po.id)

    outcome = request.POST.get("outcome", "COMPLETED").upper()
    notes = request.POST.get("receiving_notes", "").strip()
    photo = request.FILES.get("delivery_note_photo")

    if outcome == "COMPLETED":
        record_po_receiving(po, outcome="COMPLETED", delivery_note_photo=photo, notes=notes)
        messages.success(
            request,
            f"Surat Jalan {po.po_number} disetujui penuh ({po.ordered_qty.normalize()} {po.unit}). Tagihan otomatis tercatat di Keuangan.",
        )

    elif outcome == "COMPLETED_ADJUSTED":
        rec_qty = _parse_dec(request.POST.get("received_qty"))
        if rec_qty is None or rec_qty <= 0 or rec_qty >= po.ordered_qty:
            messages.error(
                request,
                f"Untuk Koreksi Berat Surat Jalan, isi berat diterima aktual lebih dari 0 dan kurang dari {po.ordered_qty.normalize()} {po.unit}.",
            )
            return redirect("procurement:po_detail", po_id=po.id)

        record_po_receiving(
            po,
            outcome="COMPLETED_ADJUSTED",
            received_qty=rec_qty,
            delivery_note_photo=photo,
            notes=notes,
        )
        messages.success(
            request,
            f"Koreksi Surat Jalan {po.po_number} tercatat: potongan Rp {int(po.deduction_amount):,}".replace(",", ".")
            + " otomatis memotong tagihan bersih & pemberitahuan telah dikirim ke WA pemasok.",
        )

    elif outcome == "REJECTED":
        record_po_receiving(po, outcome="REJECTED", notes=notes)
        if po.status == PurchaseOrder.Status.PENDING_BACKUP_APPROVAL and po.proposed_backup_supplier:
            messages.warning(
                request,
                f"Surat Jalan ditolak & barang dikembalikan ke sopir. Skor reputasi {po.supplier.supplier_name} diturunkan. "
                f"Kandidat pemasok cadangan ({po.proposed_backup_supplier.supplier_name}) menunggu persetujuan Anda.",
            )
        else:
            messages.error(
                request,
                f"Surat Jalan ditolak & tidak ada pemasok cadangan tersisa di jaringan. Status beralih ke Beli Mandiri Darurat.",
            )

    return redirect("procurement:po_detail", po_id=po.id)


@login_required
def backup_approve(request, po_id):
    """
    Tahap 4 — Menyetujui pemasok cadangan (kirim PO cadangan ke WA)
    atau menolak (cari pemasok cadangan berikutnya) (Auth: Manager).
    """
    if request.method != "POST":
        return redirect("procurement:po_detail", po_id=po_id)

    kitchen = get_manager_kitchen(request.user)
    po = get_object_or_404(
        PurchaseOrder.objects.select_related("cycle", "cycle__kitchen", "proposed_backup_supplier"),
        pk=po_id,
        cycle__kitchen=kitchen,
    )

    if po.status != PurchaseOrder.Status.PENDING_BACKUP_APPROVAL:
        return redirect("procurement:po_detail", po_id=po.id)

    decision = request.POST.get("decision", "approve").strip()
    result_po = handle_backup_supplier_decision(po, decision=decision)

    if decision == "approve" and result_po.id != po.id:
        messages.success(
            request,
            f"Pemasok cadangan disetujui: {result_po.po_number} resmi dikirim ke WhatsApp {result_po.supplier.supplier_name}.",
        )
        return redirect("procurement:po_detail", po_id=result_po.id)

    if result_po.status == PurchaseOrder.Status.PENDING_BACKUP_APPROVAL and result_po.proposed_backup_supplier:
        messages.info(
            request,
            f"Kandidat sebelumnya ditolak. Sistem mengusulkan kandidat cadangan berikutnya: {result_po.proposed_backup_supplier.supplier_name}.",
        )
    else:
        messages.warning(
            request,
            "Seluruh kandidat pemasok cadangan habis. Silakan catat Beli Mandiri / Darurat untuk menutup kebutuhan ini.",
        )
    return redirect("procurement:po_detail", po_id=result_po.id)
