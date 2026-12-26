from django.urls import path
from . import views

app_name = "procurement"

urlpatterns = [
    path("", views.procurement_view, name="procurement_view"),
    path("create/", views.cycle_create, name="cycle_create"),
    path("cycles/<uuid:cycle_id>/", views.cycle_detail, name="cycle_detail"),
    path("cycles/<uuid:cycle_id>/offer-action/", views.offer_action, name="offer_action"),
    path("cycles/<uuid:cycle_id>/approve-po/", views.po_approve, name="po_approve"),
    path("po/<uuid:po_id>/", views.po_detail, name="po_detail"),
    path("po/<uuid:po_id>/receive/", views.po_receive, name="po_receive"),
    path("po/<uuid:po_id>/backup-approve/", views.backup_approve, name="backup_approve"),
]
