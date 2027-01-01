from django.urls import path

from . import views

app_name = "inventory"

urlpatterns = [
    path("items/", views.item_list, name="items"),
    path("items/new/", views.item_create, name="item_new"),
    path("items/<int:pk>/", views.item_detail, name="item"),
    path("items/<int:pk>/edit/", views.item_edit, name="item_edit"),
    path("stock/", views.stock_list, name="stock"),
    path("stock/receive/", views.receive, name="receive"),
    path("stock/<int:pk>/issue/", views.issue, name="issue"),
    path("stock/<int:pk>/discard/", views.discard, name="discard"),
    path("stock/<int:pk>/move/", views.transfer, name="transfer"),
    path("items/<int:pk>/delete/", views.item_delete, name="item_delete"),
    path("categories/", views.lookup_list, {"key": "categories"}, name="categories"),
    path("locations/", views.lookup_list, {"key": "locations"}, name="locations"),
    path("suppliers/", views.lookup_list, {"key": "suppliers"}, name="suppliers"),
    path("categories/<int:pk>/edit/", views.lookup_edit, {"key": "categories"}, name="categories_edit"),
    path("locations/<int:pk>/edit/", views.lookup_edit, {"key": "locations"}, name="locations_edit"),
    path("suppliers/<int:pk>/edit/", views.lookup_edit, {"key": "suppliers"}, name="suppliers_edit"),
    path("categories/<int:pk>/delete/", views.lookup_delete, {"key": "categories"}, name="categories_delete"),
    path("locations/<int:pk>/delete/", views.lookup_delete, {"key": "locations"}, name="locations_delete"),
    path("suppliers/<int:pk>/delete/", views.lookup_delete, {"key": "suppliers"}, name="suppliers_delete"),
]
