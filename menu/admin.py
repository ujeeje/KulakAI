from django.contrib import admin
from .models import Menu, RecipeComponent


class RecipeComponentInline(admin.TabularInline):
    model = RecipeComponent
    extra = 1


@admin.register(Menu)
class MenuAdmin(admin.ModelAdmin):
    list_display = ("menu_name", "kitchen", "is_active", "created_at")
    list_filter = ("is_active",)
    search_fields = ("menu_name", "kitchen__kitchen_name")
    inlines = [RecipeComponentInline]
