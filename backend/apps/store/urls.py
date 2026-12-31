from django.urls import path

from apps.store import views

app_name = "store"

urlpatterns = [
    path("como-funciona/", views.how_it_works, name="how_it_works"),
    path("termos/", views.terms, name="terms"),
    path("privacidade/", views.privacy, name="privacy"),
    path("robots.txt", views.robots, name="robots"),
    path("sitemap.xml", views.sitemap, name="sitemap"),
    path("saude/", views.health, name="health"),
]
