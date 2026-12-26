from decimal import Decimal, InvalidOperation
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from profiles.utils import get_manager_kitchen
from .models import Invoice, build_va_number


@login_required
def finance_view(request):
    """
    Menampilkan dasbor Keuangan: ringkasan belanja & potongan Surat Jalan,
    tagihan per kirim VA, rekap bulanan (GROUP BY supplier, billing_period),
    pengeluaran darurat, serta riwayat pembayaran (Auth: Manager).
    """
    kitchen = get_manager_kitchen(request.user)
    all_invoices = Invoice.objects.filter(kitchen=kitchen).select_related("supplier", "purchase_order")

    totals = all_invoices.aggregate(
        gross=Sum("gross_amount"),
        deduction=Sum("deduction_amount"),
        net=Sum("net_amount"),
    )

    per_delivery_unpaid = list(
        all_invoices.filter(
            invoice_type=Invoice.InvoiceType.PER_DELIVERY,
            status=Invoice.Status.UNPAID,
        )
    )

    # GROUP BY supplier, billing_period untuk Rekap Kontrak Bulanan yang masih IN_RECAP
    recap_Summary_qs = (
        Invoice.objects.filter(
            kitchen=kitchen,
            invoice_type=Invoice.InvoiceType.MONTHLY_CONTRACT,
            status=Invoice.Status.IN_RECAP,
            supplier__isnull=False,
        )
        .values(
            "supplier_id",
            "supplier__supplier_name",
            "supplier__whatsapp_number",
            "supplier__contact_name",
            "billing_period",
        )
        .annotate(
            po_count=Count("id"),
            total_gross=Sum("gross_amount"),
            total_deduction=Sum("deduction_amount"),
            total_net=Sum("net_amount"),
        )
        .order_by("-billing_period", "supplier__supplier_name")
    )

    recap_groups = []
    recap_items_all = list(
        all_invoices.filter(
            invoice_type=Invoice.InvoiceType.MONTHLY_CONTRACT,
            status=Invoice.Status.IN_RECAP,
        )
    )
    for grp in recap_Summary_qs:
        items = [
            inv
            for inv in recap_items_all
            if inv.supplier_id == grp["supplier_id"] and inv.billing_period == grp["billing_period"]
        ]
        preview_va = build_va_number(
            kitchen.preferred_va_bank,
            f"RECAP-{grp['supplier_id']}-{grp['billing_period']}",
        )
        recap_groups.append(
            {
                **grp,
                "items": items,
                "preview_va": preview_va,
            }
        )

    emergency_invoices = list(
        all_invoices.filter(invoice_type=Invoice.InvoiceType.EMERGENCY)
    )
    paid_history = list(
        all_invoices.filter(status=Invoice.Status.PAID).order_by("-paid_at", "-created_at")
    )

    unpaid_va_sum = sum((i.net_amount for i in per_delivery_unpaid), Decimal("0"))
    in_recap_sum = sum((g["total_net"] or Decimal("0") for g in recap_groups), Decimal("0"))
    emergency_sum = sum((i.net_amount for i in emergency_invoices), Decimal("0"))

    return render(
        request,
        "finance/finance_dashboard.html",
        {
            "page_title": "Finance",
            "page_subtitle": "Locked Surat Jalan invoices, monthly contract recaps, and emergency cash purchases.",
            "kitchen": kitchen,
            "summary": {
                "total_net": totals["net"] or Decimal("0"),
                "total_deduction": totals["deduction"] or Decimal("0"),
                "unpaid_va_sum": unpaid_va_sum,
                "in_recap_sum": in_recap_sum,
                "emergency_sum": emergency_sum,
            },
            "per_delivery_unpaid": per_delivery_unpaid,
            "recap_groups": recap_groups,
            "emergency_invoices": emergency_invoices,
            "paid_history": paid_history,
        },
    )


@login_required
def invoice_pay(request):
    """
    Mengonfirmasi pelunasan tagihan via VA:
    1) Single invoice_id (PER_DELIVERY)
    2) Grup (supplier_id, billing_period) sekaligus (MONTHLY_CONTRACT -> 1 nomor VA & kirim rekap WA)
    (Auth: Manager)
    """
    if request.method != "POST":
        return redirect("finance:finance_view")

    kitchen = get_manager_kitchen(request.user)
    now = timezone.now()

    invoice_id = request.POST.get("invoice_id", "").strip()
    supplier_id = request.POST.get("supplier_id", "").strip()
    billing_period = request.POST.get("billing_period", "").strip()

    if invoice_id:
        inv = get_object_or_404(Invoice, pk=invoice_id, kitchen=kitchen)
        if inv.status != Invoice.Status.PAID:
            if not inv.va_number:
                inv.va_number = build_va_number(kitchen.preferred_va_bank, inv.id)
            inv.status = Invoice.Status.PAID
            inv.paid_at = now
            inv.save(update_fields=["va_number", "status", "paid_at"])
            sup_info = f" ke {inv.supplier.supplier_name}" if inv.supplier else ""
            messages.success(
                request,
                f"Pembayaran {inv.va_number} sebesar Rp {int(inv.net_amount):,}".replace(",", ".")
                + f"{sup_info} berhasil dikonfirmasi LUNAS.",
            )
        return redirect("finance:finance_view")

    if supplier_id and billing_period:
        batch_qs = Invoice.objects.filter(
            kitchen=kitchen,
            supplier_id=supplier_id,
            billing_period=billing_period,
            invoice_type=Invoice.InvoiceType.MONTHLY_CONTRACT,
            status__in=[Invoice.Status.IN_RECAP, Invoice.Status.UNPAID],
        ).select_related("supplier")

        batch_list = list(batch_qs)
        if not batch_list:
            messages.warning(request, "Tidak ada tagihan rekap bulanan yang menunggu pelunasan untuk periode tersebut.")
            return redirect("finance:finance_view")

        supplier = batch_list[0].supplier
        unified_va = build_va_number(
            kitchen.preferred_va_bank,
            f"RECAP-{supplier_id}-{billing_period}",
        )
        total_net = sum((item.net_amount for item in batch_list), Decimal("0"))

        with transaction.atomic():
            batch_qs.update(
                va_number=unified_va,
                status=Invoice.Status.PAID,
                paid_at=now,
            )

        formatted_net = f"Rp {int(total_net):,}".replace(",", ".")
        messages.success(
            request,
            f"Rekap kontrak periode {billing_period} ({len(batch_list)} PO · {formatted_net}) lunas via {unified_va}. "
            f"Rincian rekap & bukti pelunasan telah dikirim ke WhatsApp {supplier.supplier_name} ({supplier.whatsapp_number}).",
        )

    return redirect("finance:finance_view")


@login_required
def invoice_create(request):
    """
    Mencatat pengeluaran beli mandiri / ubah menu darurat (invoice_type = EMERGENCY, status langsung PAID).
    Menerima opsional ?po_id=<uuid> untuk otomatis menutup status PO dari EMERGENCY_MANUAL -> COMPLETED.
    (Auth: Manager)
    """
    kitchen = get_manager_kitchen(request.user)
    po_id = (request.GET.get("po_id") or request.POST.get("po_id") or "").strip()
    linked_po = None

    if po_id:
        from procurement.models import PurchaseOrder
        linked_po = PurchaseOrder.objects.filter(
            pk=po_id,
            cycle__kitchen=kitchen,
        ).select_related("cycle", "supplier").first()

    default_period = timezone.localdate().strftime("%Y-%m")
    default_desc = ""
    default_amount = ""

    if linked_po:
        default_period = linked_po.cycle.target_date.strftime("%Y-%m")
        default_desc = f"Beli mandiri darurat pengganti {linked_po.po_number} ({linked_po.item_name} {linked_po.ordered_qty.normalize()} {linked_po.unit})"
        default_amount = str(int(linked_po.gross_amount))

    form_data = {
        "billing_period": default_period,
        "description": default_desc,
        "gross_amount": default_amount,
    }

    if request.method == "POST":
        form_data["billing_period"] = request.POST.get("billing_period", default_period).strip() or default_period
        form_data["description"] = request.POST.get("description", "").strip()
        raw_amount = request.POST.get("gross_amount", "").strip().replace(".", "").replace(",", "")
        receipt_photo = request.FILES.get("receipt_photo")

        errors = []
        if not form_data["description"]:
            errors.append("Keterangan pembelian darurat / nama bahan wajib diisi.")

        try:
            amount_dec = Decimal(raw_amount)
            if amount_dec <= 0:
                errors.append("Nominal pengeluaran harus lebih dari Rp 0.")
        except (InvalidOperation, ValueError):
            amount_dec = Decimal("0")
            errors.append("Nominal pengeluaran harus berupa angka Rupiah yang valid.")

        if errors:
            for err in errors:
                messages.error(request, err)
        else:
            with transaction.atomic():
                inv = Invoice.objects.create(
                    kitchen=kitchen,
                    supplier=None,
                    purchase_order=linked_po,
                    invoice_type=Invoice.InvoiceType.EMERGENCY,
                    billing_period=form_data["billing_period"][:7],
                    description=form_data["description"],
                    gross_amount=amount_dec,
                    deduction_amount=Decimal("0.00"),
                    net_amount=amount_dec,
                    va_number="",
                    receipt_photo=receipt_photo,
                    status=Invoice.Status.PAID,
                    paid_at=timezone.now(),
                )
                if linked_po and linked_po.status == "EMERGENCY_MANUAL":
                    from procurement.services import sync_cycle_completion
                    linked_po.status = "COMPLETED"
                    linked_po.received_qty = linked_po.ordered_qty
                    linked_po.receiving_notes = (
                        f"{linked_po.receiving_notes}\n[Ditutup via Beli Mandiri Darurat: {inv.description}]".strip()
                    )
                    linked_po.save()
                    sync_cycle_completion(linked_po.cycle)

            messages.success(
                request,
                "Pengeluaran beli mandiri darurat berhasil dicatat sebagai LUNAS"
                + (f" dan status {linked_po.po_number} resmi ditutup." if linked_po else "."),
            )
            return redirect("finance:finance_view")

    return render(
        request,
        "finance/invoice_form.html",
        {
            "page_title": "Record Emergency Purchase",
            "page_subtitle": "Log direct market cash purchases when verified backup stock is exhausted.",
            "form_data": form_data,
            "linked_po": linked_po,
        },
    )
