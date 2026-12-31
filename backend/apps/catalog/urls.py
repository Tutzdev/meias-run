from django.urls import path

from apps.catalog import views

app_name = "catalog"

urlpatterns = [
    path("", views.home, name="home"),
    path("meias/", views.product_list, name="list"),
    path("meias/<slug:slug>/", views.product_detail, name="product"),
]
