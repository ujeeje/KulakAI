from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from django.views.generic import TemplateView

admin.site.site_header = "KulakAI Admin"
admin.site.site_title = "KulakAI Admin"

urlpatterns = [
    # Landing Page
    path("", TemplateView.as_view(template_name="landing.html"), name="landing"),
    # 5 Modul Utama KulakAI
    path("procurement/", include("procurement.urls")),
    path("menu/", include("menu.urls")),
    path("suppliers/", include("suppliers.urls")),
    path("finance/", include("finance.urls")),
    path("profiles/", include("profiles.urls")),
    # Django Admin
    path("admin/", admin.site.urls),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
