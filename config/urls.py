from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.db import connection
from django.http import JsonResponse
from django.urls import include, path
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from django.views.generic import TemplateView

admin.site.site_header = "KulakAI Admin"
admin.site.site_title = "KulakAI Admin"


@never_cache
@require_http_methods(["GET", "HEAD"])
def health_check(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception:
        return JsonResponse({"status": "error", "database": "unavailable"}, status=503)
    return JsonResponse({"status": "ok", "database": "ok"}, status=200)


urlpatterns = [
    # Landing Page & Health Check
    path("", TemplateView.as_view(template_name="landing.html"), name="landing"),
    path("health/", health_check, name="health_check"),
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
