from django.urls import path

from apps.newsletter import views, views_versand

app_name = "newsletter"

urlpatterns = [
    path("", views.anmelden, name="anmelden"),
    path("bestaetigen/<str:marke>/", views.bestaetigen, name="bestaetigen"),
    path("schreiben/", views_versand.briefe, name="briefe"),
    path("schreiben/neu/", views_versand.schreiben, name="schreiben_neu"),
    path("schreiben/<int:pk>/", views_versand.brief, name="brief"),
    path("schreiben/<int:pk>/text/", views_versand.schreiben, name="schreiben"),
    path("schreiben/<int:pk>/aktion/", views_versand.aktion, name="aktion"),
    path("schreiben/<int:pk>/stand/", views_versand.stand, name="versand_stand"),
    path("liste/", views.liste, name="liste"),
    path("liste/neu/", views.empfaenger, name="empfaenger_neu"),
    path("liste/<int:pk>/", views.empfaenger, name="empfaenger"),
    path("liste/<int:pk>/stand/", views.stand, name="stand"),
    path("liste/<int:pk>/loeschen/", views.loeschen, name="loeschen"),
    path("einlesen/", views.einlesen, name="einlesen"),
    path("abbestellen/<str:marke>/", views.abbestellen, name="abbestellen"),
]
