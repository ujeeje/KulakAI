from decimal import Decimal, InvalidOperation
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from profiles.utils import get_manager_kitchen
from suppliers.services import get_commodity_suggestions
from .models import Menu, RecipeComponent


def _parse_decimal(raw_str):
    if raw_str is None:
        return None
    cleaned = str(raw_str).strip().replace(" ", "")
    if not cleaned:
        return None
    # Support both 0,115 and 0.115
    if "," in cleaned and "." not in cleaned:
        cleaned = cleaned.replace(",", ".")
    elif "," in cleaned and "." in cleaned:
        cleaned = cleaned.replace(".", "").replace(",", ".")
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        return None


def _extract_components_from_post(post_data):
    names = post_data.getlist("comp_item_name")
    qtys = post_data.getlist("comp_quantity")
    units = post_data.getlist("comp_unit")
    prices = post_data.getlist("comp_max_unit_price")

    valid_units = dict(RecipeComponent.UnitChoices.choices)
    rows = []
    errors = []

    total_rows = max(len(names), len(qtys), len(units), len(prices))
    for idx in range(total_rows):
        name = (names[idx] if idx < len(names) else "").strip()
        raw_qty = (qtys[idx] if idx < len(qtys) else "").strip()
        unit = (units[idx] if idx < len(units) else "kg").strip()
        raw_price = (prices[idx] if idx < len(prices) else "").strip()

        if not name and not raw_qty and not raw_price:
            continue

        qty_dec = _parse_decimal(raw_qty)
        price_dec = _parse_decimal(raw_price)

        if not name:
            errors.append(f"Baris komponen #{idx + 1}: Nama bahan wajib diisi.")
        if qty_dec is None or qty_dec <= 0:
            errors.append(f"Baris komponen '{name or idx + 1}': Takaran per porsi harus lebih dari 0.")
        if price_dec is None or price_dec <= 0:
            errors.append(f"Baris komponen '{name or idx + 1}': Batas anggaran satuan harus lebih dari Rp 0.")
        if unit not in valid_units:
            unit = RecipeComponent.UnitChoices.KG

        rows.append(
            {
                "item_name": name,
                "quantity": qty_dec if qty_dec is not None else raw_qty,
                "unit": unit,
                "max_unit_price": price_dec if price_dec is not None else raw_price,
            }
        )

    if not rows and not errors:
        errors.append("Menu wajib memiliki minimal 1 komponen bahan penyusun resep.")

    return rows, errors


@login_required
def menu_view(request):
    """Menampilkan daftar menu beserta rincian komponen resepnya (Auth: Manager)."""
    kitchen = get_manager_kitchen(request.user)
    show_filter = request.GET.get("filter", "active")

    menus_qs = Menu.objects.filter(kitchen=kitchen).prefetch_related("components")
    if show_filter == "archived":
        menus = list(menus_qs.filter(is_active=False))
    elif show_filter == "all":
        menus = list(menus_qs)
    else:
        show_filter = "active"
        menus = list(menus_qs.filter(is_active=True))

    for m in menus:
        m.daily_budget_estimate = m.max_budget_per_portion * Decimal(kitchen.daily_portion_capacity)

    counts = {
        "active": Menu.objects.filter(kitchen=kitchen, is_active=True).count(),
        "archived": Menu.objects.filter(kitchen=kitchen, is_active=False).count(),
        "all": Menu.objects.filter(kitchen=kitchen).count(),
    }

    return render(
        request,
        "menu/menu_dashboard.html",
        {
            "page_title": "Menus",
            "page_subtitle": "Per-portion ingredient quantities and maximum unit price caps.",
            "menus": menus,
            "kitchen": kitchen,
            "show_filter": show_filter,
            "counts": counts,
        },
    )


@login_required
def menu_create(request):
    """Menambahkan menu baru beserta komponen-komponen bahan per porsi (Auth: Manager)."""
    kitchen = get_manager_kitchen(request.user)
    suggestions = get_commodity_suggestions(kitchen)

    menu_data = {
        "menu_name": "",
        "description": "",
        "is_active": True,
    }
    component_rows = [
        {"item_name": "", "quantity": "", "unit": "kg", "max_unit_price": ""},
        {"item_name": "", "quantity": "", "unit": "kg", "max_unit_price": ""},
    ]

    if request.method == "POST":
        menu_data["menu_name"] = request.POST.get("menu_name", "").strip()
        menu_data["description"] = request.POST.get("description", "").strip()
        menu_data["is_active"] = request.POST.get("is_active") == "on"

        parsed_rows, errors = _extract_components_from_post(request.POST)
        if not menu_data["menu_name"]:
            errors.insert(0, "Nama paket menu wajib diisi.")

        if errors:
            for err in errors:
                messages.error(request, err)
            if parsed_rows:
                component_rows = parsed_rows
        else:
            with transaction.atomic():
                menu = Menu.objects.create(
                    kitchen=kitchen,
                    menu_name=menu_data["menu_name"],
                    description=menu_data["description"],
                    is_active=menu_data["is_active"],
                )
                RecipeComponent.objects.bulk_create(
                    [
                        RecipeComponent(
                            menu=menu,
                            item_name=row["item_name"],
                            quantity=row["quantity"],
                            unit=row["unit"],
                            max_unit_price=row["max_unit_price"],
                        )
                        for row in parsed_rows
                    ]
                )
            messages.success(
                request,
                f"Menu '{menu.menu_name}' beserta {len(parsed_rows)} komponen resep berhasil disimpan.",
            )
            return redirect("menu:menu_view")

    return render(
        request,
        "menu/menu_form.html",
        {
            "page_title": "New Menu",
            "page_subtitle": "Define ingredient quantities per 1 portion and unit budget caps.",
            "is_edit": False,
            "menu_data": menu_data,
            "component_rows": component_rows,
            "unit_choices": RecipeComponent.UnitChoices.choices,
            "commodity_suggestions": suggestions,
        },
    )


@login_required
def menu_update(request, menu_id):
    """Mengedit data menu serta menambah, mengubah, atau menghapus komponen bahan (Auth: Manager)."""
    kitchen = get_manager_kitchen(request.user)
    menu = get_object_or_404(Menu, pk=menu_id, kitchen=kitchen)
    suggestions = get_commodity_suggestions(kitchen)

    menu_data = {
        "menu_name": menu.menu_name,
        "description": menu.description,
        "is_active": menu.is_active,
    }
    component_rows = [
        {
            "item_name": c.item_name,
            "quantity": format(c.quantity.normalize(), "f"),
            "unit": c.unit,
            "max_unit_price": int(c.max_unit_price) if c.max_unit_price == int(c.max_unit_price) else c.max_unit_price,
        }
        for c in menu.components.all()
    ]
    if not component_rows:
        component_rows = [{"item_name": "", "quantity": "", "unit": "kg", "max_unit_price": ""}]

    if request.method == "POST":
        menu_data["menu_name"] = request.POST.get("menu_name", "").strip()
        menu_data["description"] = request.POST.get("description", "").strip()
        menu_data["is_active"] = request.POST.get("is_active") == "on"

        parsed_rows, errors = _extract_components_from_post(request.POST)
        if not menu_data["menu_name"]:
            errors.insert(0, "Nama paket menu wajib diisi.")

        if errors:
            for err in errors:
                messages.error(request, err)
            if parsed_rows:
                component_rows = parsed_rows
        else:
            with transaction.atomic():
                menu.menu_name = menu_data["menu_name"]
                menu.description = menu_data["description"]
                menu.is_active = menu_data["is_active"]
                menu.save()

                menu.components.all().delete()
                RecipeComponent.objects.bulk_create(
                    [
                        RecipeComponent(
                            menu=menu,
                            item_name=row["item_name"],
                            quantity=row["quantity"],
                            unit=row["unit"],
                            max_unit_price=row["max_unit_price"],
                        )
                        for row in parsed_rows
                    ]
                )
            messages.success(request, f"Menu '{menu.menu_name}' berhasil diperbarui.")
            return redirect("menu:menu_view")

    return render(
        request,
        "menu/menu_form.html",
        {
            "page_title": f"Edit Menu · {menu.menu_name}",
            "page_subtitle": "Update per-portion recipe components or unit price caps.",
            "is_edit": True,
            "menu_obj": menu,
            "menu_data": menu_data,
            "component_rows": component_rows,
            "unit_choices": RecipeComponent.UnitChoices.choices,
            "commodity_suggestions": suggestions,
        },
    )


@login_required
def menu_delete(request, menu_id):
    """Menghapus atau menonaktifkan menu (Auth: Manager)."""
    kitchen = get_manager_kitchen(request.user)
    menu = get_object_or_404(Menu, pk=menu_id, kitchen=kitchen)

    if request.method == "POST":
        action = request.POST.get("action", "delete")
        if action == "activate":
            menu.is_active = True
            menu.save(update_fields=["is_active"])
            messages.success(request, f"Menu '{menu.menu_name}' diaktifkan kembali.")
        elif menu.cycles.exists():
            menu.is_active = False
            menu.save(update_fields=["is_active"])
            messages.warning(
                request,
                f"Menu '{menu.menu_name}' sudah memiliki riwayat siklus pengadaan sehingga diarsipkan (nonaktif) agar histori PO tetap utuh.",
            )
        else:
            name = menu.menu_name
            menu.delete()
            messages.success(request, f"Menu '{name}' berhasil dihapus.")

    return redirect("menu:menu_view")
