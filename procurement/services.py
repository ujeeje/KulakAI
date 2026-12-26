import datetime
from decimal import Decimal
from django.db import transaction
from django.utils import timezone
from finance.models import Invoice, build_va_number
from suppliers.models import Supplier
from suppliers.services import provision_verified_suppliers_for_kitchen
from .models import ProcurementCycle, PurchaseOrder, SupplierOffer


def _now_label():
    return timezone.localtime(timezone.now()).strftime("%H:%M WIB")


def _fmt_qty(val):
    dec = Decimal(str(val)).normalize()
    txt = format(dec, "f")
    if "." in txt:
        txt = txt.rstrip("0").rstrip(".")
    return txt.replace(".", ",")


def _fmt_idr(val):
    dec = int(Decimal(str(val)).quantize(Decimal("1")))
    return f"Rp {dec:,}".replace(",", ".")


def calculate_component_requirements(cycle):
    """Menghitung kebutuhan kotor, sisa stok, dan kebutuhan bersih tiap RecipeComponent."""
    snapshot = cycle.stock_snapshot if isinstance(cycle.stock_snapshot, dict) else {}
    results = []
    for comp in cycle.menu.components.all():
        gross = (Decimal(cycle.portions) * comp.quantity).quantize(Decimal("0.001"))
        raw_stock = snapshot.get(str(comp.id), "0") or "0"
        try:
            stock = max(Decimal("0"), Decimal(str(raw_stock)))
        except Exception:
            stock = Decimal("0")
        net = max(Decimal("0.000"), (gross - stock).quantize(Decimal("0.001")))
        results.append(
            {
                "component": comp,
                "gross_qty": gross,
                "stock_qty": stock,
                "net_qty": net,
                "max_budget": (net * comp.max_unit_price).quantize(Decimal("0.01")),
            }
        )
    return results


def _find_matching_suppliers(kitchen, item_name, mode="NETWORK", exclude_ids=None):
    exclude_set = {str(x) for x in (exclude_ids or [])}
    active_suppliers = [
        s
        for s in Supplier.objects.filter(kitchen=kitchen, is_active=True).order_by("-reputation_score", "supplier_name")
        if str(s.id) not in exclude_set
    ]
    matched = [s for s in active_suppliers if s.matches_item(item_name)]

    if mode == ProcurementCycle.SourcingMode.CONTRACT:
        contract_matched = [s for s in matched if s.status == Supplier.Status.CONTRACT]
        if contract_matched:
            return contract_matched[:2]
        # Fallback ke NETWORK sesuai PRD bila belum punya pemasok kontrak untuk bahan terkait

    if matched:
        return matched[:3]
    # Fallback aman bila nama bahan baru belum ada di teks komoditas
    return active_suppliers[:2]


def initiate_sourcing_for_cycle(cycle):
    """Mengirim sesi tanya harga/stok WA awal (SupplierOffer) untuk seluruh bahan yang butuh dibeli."""
    kitchen = cycle.kitchen
    provision_verified_suppliers_for_kitchen(kitchen)
    deadline = timezone.now() + datetime.timedelta(minutes=kitchen.rfq_timeout_minutes)
    requirements = calculate_component_requirements(cycle)

    created_count = 0
    for req in requirements:
        comp = req["component"]
        net_qty = req["net_qty"]
        if net_qty <= 0:
            continue

        candidates = _find_matching_suppliers(
            kitchen=kitchen,
            item_name=comp.item_name,
            mode=cycle.sourcing_mode,
        )
        for sup in candidates:
            contract_price = sup.get_contract_price(comp.item_name) if sup.status == Supplier.Status.CONTRACT else None
            if contract_price:
                msg = (
                    f"Halo {sup.contact_name} ({sup.supplier_name}), kami dari {kitchen.kitchen_name} "
                    f"(WA {kitchen.official_whatsapp_number}) konfirmasi stok kontrak {comp.item_name} "
                    f"sebanyak {_fmt_qty(net_qty)} {comp.unit} untuk kirim {cycle.target_date.strftime('%d/%m/%Y')} "
                    f"sebelum {kitchen.delivery_deadline.strftime('%H:%M')} WIB (harga kontrak {_fmt_idr(contract_price)}/{comp.unit})."
                )
            else:
                msg = (
                    f"Halo {sup.contact_name} ({sup.supplier_name}), kami dari {kitchen.kitchen_name} "
                    f"(WA {kitchen.official_whatsapp_number}) menanyakan stok, harga satuan, & ongkir untuk "
                    f"{comp.item_name} kebutuhan {_fmt_qty(net_qty)} {comp.unit} kirim {cycle.target_date.strftime('%d/%m/%Y')} "
                    f"maks pukul {kitchen.delivery_deadline.strftime('%H:%M')} WIB."
                )

            SupplierOffer.objects.create(
                cycle=cycle,
                recipe_component=comp,
                supplier=sup,
                requested_qty=net_qty,
                status=SupplierOffer.Status.WAITING_REPLY,
                response_deadline=deadline,
                message_log=[
                    {
                        "sender": "AGENT",
                        "text": msg,
                        "timestamp": _now_label(),
                    }
                ],
            )
            created_count += 1

    if created_count == 0:
        # Seluruh bahan sudah tercukupi oleh stok gudang
        cycle.status = ProcurementCycle.Status.COMPLETED
        cycle.save(update_fields=["status"])
    return created_count


def recompute_cycle_allocations(cycle):
    """
    Menyusun rekomendasi alokasi & Split-PO otomatis berdasarkan harga efektif,
    batas anggaran RecipeComponent, dan skor reputasi pemasok.
    """
    if cycle.status in (
        ProcurementCycle.Status.PO_ISSUED,
        ProcurementCycle.Status.COMPLETED,
        ProcurementCycle.Status.CANCELLED,
    ):
        return

    requirements = calculate_component_requirements(cycle)
    all_covered = True
    all_within_budget = True
    any_waiting_without_reply = False

    for req in requirements:
        comp = req["component"]
        needed = req["net_qty"]
        if needed <= 0:
            continue

        comp_offers = list(
            cycle.offers.filter(recipe_component=comp).select_related("supplier")
        )
        replied = [
            o
            for o in comp_offers
            if o.status in (SupplierOffer.Status.REPLIED, SupplierOffer.Status.SELECTED)
            and o.available_qty is not None
            and o.available_qty > 0
            and o.unit_price is not None
            and o.unit_price > 0
        ]
        waiting = [o for o in comp_offers if o.status == SupplierOffer.Status.WAITING_REPLY]

        if not replied and waiting:
            any_waiting_without_reply = True
            all_covered = False
            continue

        # Reset alokasi sebelumnya pada komponen ini
        for o in replied:
            o.allocated_qty = Decimal("0.000")
            o.status = SupplierOffer.Status.REPLIED

        # Urutkan kandidat terbaik: dalam anggaran dulu -> harga efektif termurah -> skor reputasi tertinggi
        def _rank_key(offer):
            basis = min(needed, offer.available_qty)
            prelim_eff = offer.unit_price + ((offer.shipping_fee or Decimal("0")) / basis)
            over_budget = 1 if prelim_eff > comp.max_unit_price else 0
            return (over_budget, prelim_eff, -offer.supplier.reputation_score)

        replied.sort(key=_rank_key)

        remaining = needed
        for o in replied:
            if remaining <= 0:
                o.save()
                continue
            alloc = min(remaining, o.available_qty).quantize(Decimal("0.001"))
            if alloc > 0:
                o.allocated_qty = alloc
                o.status = SupplierOffer.Status.SELECTED
                remaining = (remaining - alloc).quantize(Decimal("0.001"))
                o.save()
                if o.effective_unit_price and o.effective_unit_price > comp.max_unit_price:
                    all_within_budget = False
            else:
                o.save()

        if remaining > 0:
            all_covered = False

    if any_waiting_without_reply:
        new_status = ProcurementCycle.Status.SOURCING
    elif all_covered and all_within_budget:
        new_status = ProcurementCycle.Status.PENDING_PO_APPROVAL
    else:
        new_status = ProcurementCycle.Status.NEEDS_DECISION

    if cycle.status != new_status:
        cycle.status = new_status
        cycle.save(update_fields=["status"])


def simulate_offer_reply(offer, available_qty=None, unit_price=None, shipping_fee=None, rank_index=0, demo_split=False):
    """Mencatat balasan WA pemasok (baik input manual maupun simulasi realistis)."""
    comp = offer.recipe_component
    sup = offer.supplier
    contract_price = sup.get_contract_price(comp.item_name) if sup.status == Supplier.Status.CONTRACT else None

    if available_qty is None:
        if demo_split and rank_index == 0:
            # Sediakan 60% stok pada pemasok pertama agar Split-PO (60% + 40%) langsung terlihat jelas
            available_qty = (offer.requested_qty * Decimal("0.60")).quantize(Decimal("0.001"))
            if available_qty <= 0:
                available_qty = offer.requested_qty
        else:
            available_qty = offer.requested_qty

    if unit_price is None:
        if contract_price:
            unit_price = contract_price
        else:
            discount_factors = [Decimal("0.94"), Decimal("0.96"), Decimal("0.985")]
            factor = discount_factors[min(rank_index, len(discount_factors) - 1)]
            unit_price = (comp.max_unit_price * factor).quantize(Decimal("100"))
            if unit_price <= 0:
                unit_price = comp.max_unit_price

    if shipping_fee is None:
        shipping_fee = Decimal("0") if contract_price or rank_index == 0 else Decimal("15000")

    offer.available_qty = Decimal(str(available_qty))
    offer.unit_price = Decimal(str(unit_price))
    offer.shipping_fee = Decimal(str(shipping_fee))
    offer.status = SupplierOffer.Status.REPLIED

    logs = list(offer.message_log or [])
    ship_txt = "gratis ongkir" if offer.shipping_fee == 0 else f"ongkir {_fmt_idr(offer.shipping_fee)}"
    logs.append(
        {
            "sender": "SUPPLIER",
            "text": (
                f"Siap {offer.cycle.kitchen.kitchen_name}, stok {comp.item_name} tersedia "
                f"{_fmt_qty(offer.available_qty)} {comp.unit}, harga {_fmt_idr(offer.unit_price)}/{comp.unit}, "
                f"{ship_txt}. Siap kirim sebelum batas jam QC."
            ),
            "timestamp": _now_label(),
        }
    )
    offer.message_log = logs
    offer.save()
    recompute_cycle_allocations(offer.cycle)


def simulate_all_pending_replies(cycle, demo_split=True):
    """Menyimulasikan seluruh balasan WA yang masih WAITING_REPLY dalam 1 klik."""
    requirements = calculate_component_requirements(cycle)
    for idx_comp, req in enumerate(requirements):
        comp = req["component"]
        waiting = list(
            cycle.offers.filter(
                recipe_component=comp,
                status=SupplierOffer.Status.WAITING_REPLY,
            ).select_related("supplier")
        )
        # Aktifkan demo Split-PO pada komponen pertama yang punya >= 2 penawaran
        use_split = demo_split and idx_comp == 0 and len(waiting) >= 2
        for rank_idx, off in enumerate(waiting):
            simulate_offer_reply(off, rank_index=rank_idx, demo_split=use_split)
    recompute_cycle_allocations(cycle)


def handle_offer_timeout(offer):
    """Menandai sesi WA lewat batas waktu & otomatis menanyakan pemasok cadangan berikutnya di jaringan."""
    cycle = offer.cycle
    comp = offer.recipe_component
    offer.status = SupplierOffer.Status.TIMED_OUT
    logs = list(offer.message_log or [])
    logs.append(
        {
            "sender": "AGENT",
            "text": f"[Batas waktu {cycle.kitchen.rfq_timeout_minutes} menit terlampaui tanpa balasan — sesi dialihkan otomatis ke pemasok jaringan lain.]",
            "timestamp": _now_label(),
        }
    )
    offer.message_log = logs
    offer.allocated_qty = Decimal("0.000")
    offer.save()

    existing_sup_ids = list(
        cycle.offers.filter(recipe_component=comp).values_list("supplier_id", flat=True)
    )
    backups = _find_matching_suppliers(
        kitchen=cycle.kitchen,
        item_name=comp.item_name,
        mode=ProcurementCycle.SourcingMode.NETWORK,
        exclude_ids=existing_sup_ids,
    )
    replacement = None
    if backups:
        sup = backups[0]
        deadline = timezone.now() + datetime.timedelta(minutes=cycle.kitchen.rfq_timeout_minutes)
        replacement = SupplierOffer.objects.create(
            cycle=cycle,
            recipe_component=comp,
            supplier=sup,
            requested_qty=offer.requested_qty,
            status=SupplierOffer.Status.WAITING_REPLY,
            response_deadline=deadline,
            message_log=[
                {
                    "sender": "AGENT",
                    "text": (
                        f"[Pengalihan Otomatis Timeout] Halo {sup.contact_name} ({sup.supplier_name}), "
                        f"{cycle.kitchen.kitchen_name} menanyakan ketersediaan & harga {comp.item_name} "
                        f"{_fmt_qty(offer.requested_qty)} {comp.unit} untuk kirim {cycle.target_date.strftime('%d/%m/%Y')}."
                    ),
                    "timestamp": _now_label(),
                }
            ],
        )

    recompute_cycle_allocations(cycle)
    return replacement


def negotiate_offer_via_wa(offer, target_price):
    """Mengirim pesan nego ulang via WA dan mencatat harga balasan baru pemasok."""
    comp = offer.recipe_component
    current_price = offer.unit_price or comp.max_unit_price
    target_dec = Decimal(str(target_price))

    # Pemasok menyepakati target jika penurunan wajar (<= 12%), atau memberi diskon 6%
    floor_price = (current_price * Decimal("0.88")).quantize(Decimal("100"))
    agreed_new = max(target_dec, floor_price)
    if agreed_new > current_price:
        agreed_new = target_dec

    logs = list(offer.message_log or [])
    logs.append(
        {
            "sender": "AGENT",
            "text": (
                f"Pak/Bu {offer.supplier.contact_name}, untuk pesanan {comp.item_name} "
                f"apakah harga satuan bisa disesuaikan ke {_fmt_idr(target_dec)}/{comp.unit}?"
            ),
            "timestamp": _now_label(),
        }
    )
    logs.append(
        {
            "sender": "SUPPLIER",
            "text": (
                f"Baik untuk {offer.cycle.kitchen.kitchen_name}, kami lepas di harga "
                f"{_fmt_idr(agreed_new)}/{comp.unit}."
            ),
            "timestamp": _now_label(),
        }
    )

    offer.unit_price = agreed_new
    offer.is_negotiated = True
    offer.message_log = logs
    offer.save()
    recompute_cycle_allocations(offer.cycle)


def swap_cycle_menu(cycle, new_menu):
    """Mengganti paket menu pada Tahap 2, menghitung ulang kebutuhan, dan mengirim WA baru."""
    with transaction.atomic():
        cycle.offers.all().delete()
        cycle.menu = new_menu
        cycle.stock_snapshot = {}
        cycle.status = ProcurementCycle.Status.SOURCING
        cycle.save(update_fields=["menu", "stock_snapshot", "status"])
        initiate_sourcing_for_cycle(cycle)


def _next_po_number(target_date):
    date_part = target_date.strftime("%Y%m%d")
    prefix = f"PO-{date_part}-"
    existing_count = PurchaseOrder.objects.filter(po_number__startswith=prefix).count()
    seq = existing_count + 1
    while PurchaseOrder.objects.filter(po_number=f"{prefix}{seq:03d}").exists():
        seq += 1
    return f"{prefix}{seq:03d}"


def issue_purchase_orders_for_cycle(cycle):
    """Menerbitkan PurchaseOrder resmi untuk seluruh SupplierOffer SELECTED & mengirim PO ke WA pemasok."""
    selected_offers = list(
        cycle.offers.filter(
            status=SupplierOffer.Status.SELECTED,
            allocated_qty__gt=0,
        ).select_related("supplier", "recipe_component")
    )
    if not selected_offers:
        return []

    created_pos = []
    with transaction.atomic():
        for off in selected_offers:
            comp = off.recipe_component
            po_num = _next_po_number(cycle.target_date)
            po = PurchaseOrder.objects.create(
                cycle=cycle,
                recipe_component=comp,
                item_name=comp.item_name,
                unit=comp.unit,
                supplier=off.supplier,
                po_number=po_num,
                ordered_qty=off.allocated_qty,
                agreed_unit_price=off.unit_price,
                shipping_fee=off.shipping_fee or Decimal("0.00"),
                status=PurchaseOrder.Status.ISSUED,
                excluded_supplier_ids=[str(off.supplier_id)],
            )
            logs = list(off.message_log or [])
            logs.append(
                {
                    "sender": "AGENT",
                    "text": (
                        f"[PO RESMI {po.po_number}] Disetujui Manajer {cycle.kitchen.kitchen_name}. "
                        f"Pesanan: {po.item_name} {_fmt_qty(po.ordered_qty)} {po.unit} @ {_fmt_idr(po.agreed_unit_price)} "
                        f"(Total {_fmt_idr(po.gross_amount)}). Mohon kirim ke {cycle.kitchen.address} beserta Surat Jalan "
                        f"sebelum pukul {cycle.kitchen.delivery_deadline.strftime('%H:%M')} WIB."
                    ),
                    "timestamp": _now_label(),
                }
            )
            off.message_log = logs
            off.save(update_fields=["message_log"])
            created_pos.append(po)

        cycle.status = ProcurementCycle.Status.PO_ISSUED
        cycle.save(update_fields=["status"])

    return created_pos


def create_invoice_for_completed_po(po):
    """Otomatis membuat baris Invoice di modul finance begitu Surat Jalan PO selesai."""
    existing = po.invoices.first()
    if existing:
        return existing

    kitchen = po.cycle.kitchen
    supplier = po.supplier
    billing_period = po.cycle.target_date.strftime("%Y-%m")

    if supplier.status == Supplier.Status.CONTRACT:
        inv_type = Invoice.InvoiceType.MONTHLY_CONTRACT
        inv_status = Invoice.Status.IN_RECAP
        va_num = ""
    else:
        inv_type = Invoice.InvoiceType.PER_DELIVERY
        inv_status = Invoice.Status.UNPAID
        va_num = build_va_number(kitchen.preferred_va_bank, po.po_number)

    adj_note = ""
    if po.status == PurchaseOrder.Status.COMPLETED_ADJUSTED and po.received_qty is not None:
        adj_note = f" (Diterima riil {_fmt_qty(po.received_qty)}/{_fmt_qty(po.ordered_qty)} {po.unit})"

    return Invoice.objects.create(
        kitchen=kitchen,
        supplier=supplier,
        purchase_order=po,
        invoice_type=inv_type,
        billing_period=billing_period,
        description=f"{po.item_name} {_fmt_qty(po.ordered_qty)} {po.unit}{adj_note}",
        gross_amount=po.gross_amount,
        deduction_amount=po.deduction_amount,
        net_amount=po.net_amount,
        va_number=va_num,
        status=inv_status,
    )


def sync_cycle_completion(cycle):
    """Menandai siklus menjadi COMPLETED (Tahap 5) jika seluruh PO aktif (non-CANCELLED) sudah selesai."""
    active_pos = list(
        cycle.purchase_orders.exclude(status=PurchaseOrder.Status.CANCELLED)
    )
    if active_pos and all(
        p.status in (PurchaseOrder.Status.COMPLETED, PurchaseOrder.Status.COMPLETED_ADJUSTED)
        for p in active_pos
    ):
        cycle.status = ProcurementCycle.Status.COMPLETED
        cycle.save(update_fields=["status"])
        return True
    return False


def _pick_next_backup_supplier(po):
    excluded = {str(x) for x in (po.excluded_supplier_ids or [])}
    excluded.add(str(po.supplier_id))

    candidates = [
        s
        for s in Supplier.objects.filter(kitchen=po.cycle.kitchen, is_active=True).order_by("-reputation_score")
        if str(s.id) not in excluded and s.matches_item(po.item_name)
    ]
    return candidates[0] if candidates else None


def record_po_receiving(po, outcome, received_qty=None, delivery_note_photo=None, notes=""):
    """Mencatat hasil pemeriksaan fisik & Surat Jalan di depan sopir (Tahap 4 -> Tahap 5)."""
    with transaction.atomic():
        sup = po.supplier

        if outcome == "COMPLETED":
            po.received_qty = po.ordered_qty
            po.deduction_amount = Decimal("0.00")
            if delivery_note_photo:
                po.delivery_note_photo = delivery_note_photo
            po.receiving_notes = notes
            po.status = PurchaseOrder.Status.COMPLETED
            po.save()

            sup.reputation_score = min(Decimal("100.0"), sup.reputation_score + Decimal("0.5"))
            sup.save(update_fields=["reputation_score"])

            create_invoice_for_completed_po(po)
            sync_cycle_completion(po.cycle)

        elif outcome == "COMPLETED_ADJUSTED":
            po.received_qty = Decimal(str(received_qty))
            if delivery_note_photo:
                po.delivery_note_photo = delivery_note_photo
            po.receiving_notes = notes
            po.status = PurchaseOrder.Status.COMPLETED_ADJUSTED
            po.save()

            sup.reputation_score = max(Decimal("0.0"), sup.reputation_score - Decimal("1.5"))
            sup.save(update_fields=["reputation_score"])

            create_invoice_for_completed_po(po)
            sync_cycle_completion(po.cycle)

        elif outcome == "REJECTED":
            excluded = list(po.excluded_supplier_ids or [])
            if str(sup.id) not in excluded:
                excluded.append(str(sup.id))
            po.excluded_supplier_ids = excluded
            po.receiving_notes = notes or "Barang tidak lolos QC fisik / Surat Jalan ditolak di depan sopir."

            sup.reputation_score = max(Decimal("0.0"), sup.reputation_score - Decimal("8.0"))
            sup.save(update_fields=["reputation_score"])

            candidate = _pick_next_backup_supplier(po)
            if candidate:
                po.proposed_backup_supplier = candidate
                po.status = PurchaseOrder.Status.PENDING_BACKUP_APPROVAL
            else:
                po.proposed_backup_supplier = None
                po.status = PurchaseOrder.Status.EMERGENCY_MANUAL
            po.save()


def handle_backup_supplier_decision(po, decision):
    """Menyetujui kandidat pemasok cadangan (terbitkan PO pengganti) atau menolak (cari berikutnya)."""
    with transaction.atomic():
        if decision == "approve" and po.proposed_backup_supplier:
            candidate = po.proposed_backup_supplier
            excluded = list(po.excluded_supplier_ids or [])
            if str(candidate.id) not in excluded:
                excluded.append(str(candidate.id))

            # Cek apakah kandidat pernah membalas harga di siklus ini, atau punya harga kontrak
            prev_offer = (
                po.cycle.offers.filter(
                    recipe_component=po.recipe_component,
                    supplier=candidate,
                    unit_price__isnull=False,
                )
                .order_by("-created_at")
                .first()
            )
            if prev_offer and prev_offer.unit_price:
                backup_price = prev_offer.unit_price
                backup_ship = prev_offer.shipping_fee or Decimal("0.00")
            else:
                c_price = candidate.get_contract_price(po.item_name)
                backup_price = c_price if c_price else po.agreed_unit_price
                backup_ship = Decimal("0.00")

            po.status = PurchaseOrder.Status.CANCELLED
            po.save(update_fields=["status"])

            new_po = PurchaseOrder.objects.create(
                cycle=po.cycle,
                recipe_component=po.recipe_component,
                item_name=po.item_name,
                unit=po.unit,
                supplier=candidate,
                po_number=_next_po_number(po.cycle.target_date),
                ordered_qty=po.ordered_qty,
                agreed_unit_price=backup_price,
                shipping_fee=backup_ship,
                is_backup=True,
                excluded_supplier_ids=excluded,
                receiving_notes=f"PO Cadangan pengganti {po.po_number}.",
                status=PurchaseOrder.Status.ISSUED,
            )
            return new_po

        # Jika ditolak, kecualikan kandidat ini dan cari kandidat berikutnya
        excluded = list(po.excluded_supplier_ids or [])
        if po.proposed_backup_supplier_id and str(po.proposed_backup_supplier_id) not in excluded:
            excluded.append(str(po.proposed_backup_supplier_id))
        po.excluded_supplier_ids = excluded

        next_candidate = _pick_next_backup_supplier(po)
        if next_candidate:
            po.proposed_backup_supplier = next_candidate
            po.status = PurchaseOrder.Status.PENDING_BACKUP_APPROVAL
        else:
            po.proposed_backup_supplier = None
            po.status = PurchaseOrder.Status.EMERGENCY_MANUAL
        po.save()
        return po
