from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from .models import KitchenProfile, User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    ordering = ("email",)
    list_display = ("email", "full_name", "is_active", "is_staff", "date_joined")
    search_fields = ("email", "full_name")
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Identitas Manajer", {"fields": ("full_name",)}),
        ("Hak Akses", {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")}),
        ("Waktu", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("email", "full_name", "password1", "password2", "is_staff", "is_active"),
            },
        ),
    )


@admin.register(KitchenProfile)
class KitchenProfileAdmin(admin.ModelAdmin):
    list_display = (
        "kitchen_name",
        "manager",
        "daily_portion_capacity",
        "official_whatsapp_number",
        "preferred_va_bank",
        "updated_at",
    )
    search_fields = ("kitchen_name", "manager__full_name", "manager__email", "official_whatsapp_number")
