from django.urls import path

from apps.newsletter import views

app_name = "newsletter"

urlpatterns = [
    path("liste/", views.liste, name="liste"),
    path("liste/neu/", views.empfaenger, name="empfaenger_neu"),
    path("liste/<int:pk>/", views.empfaenger, name="empfaenger"),
    path("liste/<int:pk>/stand/", views.stand, name="stand"),
    path("liste/<int:pk>/loeschen/", views.loeschen, name="loeschen"),
    path("einlesen/", views.einlesen, name="einlesen"),
    path("abbestellen/<str:marke>/", views.abbestellen, name="abbestellen"),
]
