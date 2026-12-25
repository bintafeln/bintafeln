from django.urls import path

from apps.mitglieder import views

app_name = "mitglieder"

urlpatterns = [
    path("", views.liste, name="liste"),
    path("spalten/", views.spalten, name="spalten"),
    path("neu/", views.bearbeiten, name="neu"),
    path("einstellungen/", views.einstellungen, name="einstellungen"),
    path("versammlung/", views.versammlung, name="versammlung"),
    path("versammlung/teilnehmerliste/", views.versammlung_liste, name="versammlung_liste"),
    path("versammlung/zeigen/", views.versammlung_zeigen, name="versammlung_zeigen"),
    path("versammlung/schritt/", views.versammlung_schritt, name="versammlung_schritt"),
    path("versammlung/punkt/neu/", views.punkt_neu, name="punkt_neu"),
    path("versammlung/punkt/<int:pk>/", views.punkt, name="punkt"),
    path("versammlung/punkt/<int:pk>/loeschen/", views.punkt_loeschen, name="punkt_loeschen"),
    path("<int:pk>/", views.mitglied, name="mitglied"),
    path("<int:pk>/bearbeiten/", views.bearbeiten, name="bearbeiten"),
    path("<int:pk>/loeschen/", views.loeschen, name="loeschen"),
]
