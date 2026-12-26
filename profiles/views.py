import datetime
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import redirect, render
from .models import KitchenProfile, User
from .utils import get_manager_kitchen


def _parse_time_or_default(raw_value, default_time=datetime.time(5, 0)):
    if not raw_value:
        return default_time
    try:
        parts = raw_value.strip().split(":")
        return datetime.time(int(parts[0]), int(parts[1]))
    except (ValueError, IndexError):
        return default_time


def register_view(request):
    """Registrasi akun Manajer Dapur beserta pembuatan profil dapur awal (Auth: Guest)."""
    if request.user.is_authenticated:
        return redirect("procurement:procurement_view")

    form_data = {
        "full_name": "",
        "email": "",
        "kitchen_name": "",
        "address": "",
        "daily_portion_capacity": "1000",
        "official_whatsapp_number": "",
        "rfq_timeout_minutes": "90",
        "delivery_deadline": "05:00",
        "preferred_va_bank": "BCA",
    }

    if request.method == "POST":
        for key in form_data:
            form_data[key] = request.POST.get(key, form_data[key]).strip()
        password = request.POST.get("password", "")
        password_confirm = request.POST.get("password_confirm", "")

        errors = []
        if not form_data["full_name"]:
            errors.append("Nama lengkap Manajer wajib diisi.")
        if not form_data["email"]:
            errors.append("Email login wajib diisi.")
        elif User.objects.filter(email__iexact=form_data["email"]).exists():
            errors.append("Email tersebut sudah terdaftar. Silakan masuk menggunakan akun Anda.")
        if len(password) < 6:
            errors.append("Kata sandi minimal 6 karakter.")
        elif password != password_confirm:
            errors.append("Konfirmasi kata sandi tidak cocok.")
        if not form_data["kitchen_name"]:
            errors.append("Nama dapur / katering wajib diisi.")
        if not form_data["official_whatsapp_number"]:
            errors.append("Nomor WhatsApp resmi dapur wajib diisi.")
        if not form_data["address"]:
            errors.append("Alamat pengiriman dapur wajib diisi.")

        try:
            capacity = max(1, int(form_data["daily_portion_capacity"] or 1000))
        except ValueError:
            capacity = 1000
            errors.append("Kapasitas porsi harian harus berupa angka.")

        try:
            timeout_mins = max(5, int(form_data["rfq_timeout_minutes"] or 90))
        except ValueError:
            timeout_mins = 90

        bank = form_data["preferred_va_bank"]
        if bank not in dict(KitchenProfile.BankChoices.choices):
            bank = KitchenProfile.BankChoices.BCA

        if errors:
            for err in errors:
                messages.error(request, err)
        else:
            with transaction.atomic():
                user = User.objects.create_user(
                    email=form_data["email"].lower(),
                    full_name=form_data["full_name"],
                    password=password,
                )
                kitchen = KitchenProfile.objects.create(
                    manager=user,
                    kitchen_name=form_data["kitchen_name"],
                    address=form_data["address"],
                    daily_portion_capacity=capacity,
                    official_whatsapp_number=form_data["official_whatsapp_number"],
                    rfq_timeout_minutes=timeout_mins,
                    delivery_deadline=_parse_time_or_default(form_data["delivery_deadline"]),
                    preferred_va_bank=bank,
                )
                from suppliers.services import provision_verified_suppliers_for_kitchen
                provision_verified_suppliers_for_kitchen(kitchen)

            login(request, user)
            messages.success(
                request,
                f"Selamat datang, {user.full_name}. Profil {kitchen.kitchen_name} dan jaringan pemasok terverifikasi sudah siap.",
            )
            return redirect("procurement:procurement_view")

    return render(
        request,
        "profiles/register.html",
        {
            "auth_page": True,
            "page_title": "Registrasi Dapur",
            "form_data": form_data,
            "bank_choices": KitchenProfile.BankChoices.choices,
        },
    )


def login_view(request):
    """Login Manajer Dapur menggunakan email dan kata sandi (Auth: Guest)."""
    if request.user.is_authenticated:
        return redirect("procurement:procurement_view")

    next_url = request.GET.get("next") or request.POST.get("next") or "/procurement/"
    email_val = ""

    if request.method == "POST":
        if request.POST.get("demo_login") == "1":
            from procurement.demo_seed import ensure_demo_workspace
            demo_user = ensure_demo_workspace()
            login(request, demo_user)
            messages.success(
                request,
                f"Masuk sebagai akun demo: {demo_user.kitchenprofile.kitchen_name}.",
            )
            return redirect(next_url)

        email_val = request.POST.get("email", "").strip().lower()
        password = request.POST.get("password", "")
        user = authenticate(request, email=email_val, password=password)
        if user is not None:
            if not user.is_active:
                messages.error(request, "Akun ini sedang dinonaktifkan.")
            else:
                login(request, user)
                get_manager_kitchen(user)
                return redirect(next_url)
        else:
            messages.error(request, "Email atau kata sandi tidak sesuai.")

    return render(
        request,
        "profiles/login.html",
        {
            "auth_page": True,
            "page_title": "Masuk Manajer Dapur",
            "email_val": email_val,
            "next_url": next_url,
        },
    )


@login_required
def logout_view(request):
    """Keluar dari sesi aktif Manajer Dapur (Auth: Manager)."""
    logout(request)
    messages.info(request, "Anda telah keluar dari ruang kerja KulakAI.")
    return redirect("profiles:login")


@login_required
def profile_view(request):
    """Menampilkan detail profil Manajer Dapur, identitas dapur, WA resmi, dan batas waktu (Auth: Manager)."""
    kitchen = get_manager_kitchen(request.user)
    from menu.models import Menu
    from procurement.models import ProcurementCycle, PurchaseOrder
    from suppliers.models import Supplier
    from django.db.models import Q

    stats = {
        "menu_count": Menu.objects.filter(kitchen=kitchen, is_active=True).count(),
        "network_supplier_count": Supplier.objects.filter(kitchen=kitchen, is_active=True).count(),
        "partner_supplier_count": Supplier.objects.filter(kitchen=kitchen)
        .filter(Q(purchase_orders__isnull=False) | Q(status=Supplier.Status.CONTRACT))
        .distinct()
        .count(),
        "cycle_count": ProcurementCycle.objects.filter(kitchen=kitchen).count(),
        "completed_po_count": PurchaseOrder.objects.filter(
            cycle__kitchen=kitchen,
            status__in=["COMPLETED", "COMPLETED_ADJUSTED"],
        ).count(),
    }

    return render(
        request,
        "profiles/profile_dashboard.html",
        {
            "page_title": "Kitchen Profile",
            "page_subtitle": "Single-kitchen identity, official WhatsApp sender, timeout thresholds, and VA settlement bank.",
            "kitchen": kitchen,
            "stats": stats,
        },
    )


@login_required
def profile_update(request):
    """Mengedit data profil Manajer Dapur, identitas dapur, WA resmi, batas waktu & bank VA (Auth: Manager)."""
    kitchen = get_manager_kitchen(request.user)
    user = request.user

    if request.method == "POST":
        full_name = request.POST.get("full_name", "").strip()
        email = request.POST.get("email", "").strip().lower()
        kitchen_name = request.POST.get("kitchen_name", "").strip()
        address = request.POST.get("address", "").strip()
        official_wa = request.POST.get("official_whatsapp_number", "").strip()
        new_password = request.POST.get("new_password", "")

        errors = []
        if not full_name:
            errors.append("Nama lengkap Manajer wajib diisi.")
        if not email:
            errors.append("Email wajib diisi.")
        elif User.objects.filter(email__iexact=email).exclude(pk=user.pk).exists():
            errors.append("Email tersebut sudah dipakai oleh akun lain.")
        if not kitchen_name:
            errors.append("Nama dapur wajib diisi.")
        if not official_wa:
            errors.append("Nomor WhatsApp resmi dapur wajib diisi.")
        if not address:
            errors.append("Alamat dapur wajib diisi.")
        if new_password and len(new_password) < 6:
            errors.append("Kata sandi baru minimal 6 karakter.")

        try:
            capacity = max(1, int(request.POST.get("daily_portion_capacity", kitchen.daily_portion_capacity)))
        except ValueError:
            capacity = kitchen.daily_portion_capacity
            errors.append("Kapasitas porsi harian harus berupa angka bulat.")

        try:
            timeout_mins = max(5, int(request.POST.get("rfq_timeout_minutes", kitchen.rfq_timeout_minutes)))
        except ValueError:
            timeout_mins = kitchen.rfq_timeout_minutes
            errors.append("Batas waktu tunggu WA harus berupa angka menit.")

        bank = request.POST.get("preferred_va_bank", kitchen.preferred_va_bank)
        if bank not in dict(KitchenProfile.BankChoices.choices):
            bank = kitchen.preferred_va_bank

        deadline = _parse_time_or_default(
            request.POST.get("delivery_deadline"),
            default_time=kitchen.delivery_deadline,
        )

        if errors:
            for err in errors:
                messages.error(request, err)
        else:
            with transaction.atomic():
                user.full_name = full_name
                user.email = email
                if new_password:
                    user.set_password(new_password)
                user.save()
                if new_password:
                    login(request, user)

                kitchen.kitchen_name = kitchen_name
                kitchen.address = address
                kitchen.daily_portion_capacity = capacity
                kitchen.official_whatsapp_number = official_wa
                kitchen.rfq_timeout_minutes = timeout_mins
                kitchen.delivery_deadline = deadline
                kitchen.preferred_va_bank = bank
                kitchen.save()

            messages.success(request, "Profil Manajer dan pengaturan operasional dapur berhasil diperbarui.")
            return redirect("profiles:profile_view")

    return render(
        request,
        "profiles/profile_form.html",
        {
            "page_title": "Edit Kitchen Profile",
            "page_subtitle": "Update manager credentials, delivery address for Surat Jalan, and WhatsApp parameters.",
            "kitchen": kitchen,
            "bank_choices": KitchenProfile.BankChoices.choices,
        },
    )
