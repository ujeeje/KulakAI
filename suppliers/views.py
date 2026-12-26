from decimal import Decimal, InvalidOperation
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from profiles.utils import get_manager_kitchen
from .models import Supplier
from .services import provision_verified_suppliers_for_kitchen


@login_required
def supplier_view(request):
    """
    Menampilkan daftar pemasok yang sedang/sudah pernah bertransaksi dengan dapur
    (filter Semua, Regular, dan Contract) beserta skor reputasi & total transaksi (Auth: Manager).
    """
    kitchen = get_manager_kitchen(request.user)
    provision_verified_suppliers_for_kitchen(kitchen)

    status_filter = request.GET.get("status", "ALL").upper()
    network_total = Supplier.objects.filter(kitchen=kitchen, is_active=True, is_verified=True).count()

    base_partners = (
        Supplier.objects.filter(kitchen=kitchen)
        .filter(Q(purchase_orders__isnull=False) | Q(status=Supplier.Status.CONTRACT))
        .distinct()
    )

    counts = {
        "ALL": base_partners.count(),
        "REGULAR": base_partners.filter(status=Supplier.Status.REGULAR).count(),
        "CONTRACT": base_partners.filter(status=Supplier.Status.CONTRACT).count(),
    }

    partners_qs = base_partners
    if status_filter in ("REGULAR", "CONTRACT"):
        partners_qs = partners_qs.filter(status=status_filter)
    else:
        status_filter = "ALL"

    partners = list(
        partners_qs.annotate(
            total_po_count=Count("purchase_orders", distinct=True),
            completed_po_count=Count(
                "purchase_orders",
                filter=Q(purchase_orders__status__in=["COMPLETED", "COMPLETED_ADJUSTED"]),
                distinct=True,
            ),
            total_spend=Sum(
                "purchase_orders__net_amount",
                filter=Q(purchase_orders__status__in=["COMPLETED", "COMPLETED_ADJUSTED"]),
            ),
        ).order_by("-status", "-reputation_score", "supplier_name")
    )

    return render(
        request,
        "suppliers/supplier_dashboard.html",
        {
            "page_title": "Suppliers",
            "page_subtitle": "Suppliers automatically listed from active or historical purchase orders and contracts.",
            "suppliers": partners,
            "status_filter": status_filter,
            "counts": counts,
            "network_total": network_total,
        },
    )


@login_required
def supplier_detail(request, supplier_id):
    """Menampilkan detail pemasok, WA, skor reputasi, status REGULAR/CONTRACT, harga kontrak, & riwayat PO (Auth: Manager)."""
    kitchen = get_manager_kitchen(request.user)
    supplier = get_object_or_404(Supplier, pk=supplier_id, kitchen=kitchen)

    purchase_orders = supplier.purchase_orders.select_related("cycle", "cycle__menu").order_by("-created_at")
    invoices = supplier.invoices.order_by("-created_at")

    commodity_rows = []
    prices_map = supplier.contract_prices if isinstance(supplier.contract_prices, dict) else {}
    for idx, comm in enumerate(supplier.commodity_list):
        raw_price = prices_map.get(comm, "")
        commodity_rows.append(
            {
                "index": idx,
                "name": comm,
                "price": raw_price,
            }
        )

    total_net = sum(
        (po.net_amount for po in purchase_orders if po.status in ("COMPLETED", "COMPLETED_ADJUSTED")),
        Decimal("0"),
    )

    return render(
        request,
        "suppliers/supplier_detail.html",
        {
            "page_title": supplier.supplier_name,
            "page_subtitle": f"{supplier.area} · WhatsApp {supplier.whatsapp_number} ({supplier.contact_name})",
            "supplier": supplier,
            "commodity_rows": commodity_rows,
            "purchase_orders": purchase_orders,
            "invoices": invoices,
            "total_net": total_net,
        },
    )


@login_required
def supplier_status_update(request, supplier_id):
    """Mengubah status pemasok antara REGULAR dan CONTRACT beserta contract_prices per komoditas (Auth: Manager)."""
    kitchen = get_manager_kitchen(request.user)
    supplier = get_object_or_404(Supplier, pk=supplier_id, kitchen=kitchen)

    if request.method == "POST":
        new_status = request.POST.get("status", Supplier.Status.REGULAR).upper()
        if new_status not in dict(Supplier.Status.choices):
            new_status = Supplier.Status.REGULAR

        new_prices = {}
        errors = []
        for idx, comm in enumerate(supplier.commodity_list):
            raw_val = request.POST.get(f"contract_price_{idx}", "").strip().replace(".", "").replace(",", "")
            if raw_val:
                try:
                    val = Decimal(raw_val)
                    if val <= 0:
                        errors.append(f"Harga kontrak '{comm}' harus lebih dari Rp 0.")
                    else:
                        new_prices[comm] = int(val)
                except InvalidOperation:
                    errors.append(f"Harga kontrak '{comm}' tidak valid.")

        if new_status == Supplier.Status.CONTRACT and not new_prices:
            errors.append("Untuk status CONTRACT, isi minimal 1 harga acuan kontrak komoditas.")

        if errors:
            for err in errors:
                messages.error(request, err)
        else:
            supplier.status = new_status
            if new_status == Supplier.Status.CONTRACT:
                supplier.contract_prices = new_prices
                messages.success(
                    request,
                    f"Status '{supplier.supplier_name}' diperbarui menjadi CONTRACT (Rekap Bulanan) beserta harga acuan kontrak.",
                )
            else:
                supplier.contract_prices = new_prices
                messages.success(
                    request,
                    f"Status '{supplier.supplier_name}' diperbarui menjadi REGULAR (Bayar Per Pengiriman via VA).",
                )
            supplier.save(update_fields=["status", "contract_prices"])

    return redirect("suppliers:supplier_detail", supplier_id=supplier.id)
