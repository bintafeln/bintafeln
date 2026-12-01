from django.urls import path

from apps.adressen import views

app_name = "adressen"

urlpatterns = [
    path("", views.liste, name="liste"),
    path("druckliste/", views.druckliste, name="druckliste"),
    path("sammel-bearbeiten/", views.sammel_bearbeiten, name="sammel_bearbeiten"),
    path("spalten/", views.spalten, name="spalten"),
    path(
        "kategorien-zusammenfuehren/",
        views.kategorien_zusammenfuehren,
        name="kategorien_zusammenfuehren",
    ),  # fmt: skip
    path("zusammenfuehren/", views.zusammenfuehren, name="zusammenfuehren"),
    path("neu/", views.bearbeiten, name="neu"),
    path("importieren/", views.importieren_ansicht, name="importieren"),
    path("<int:pk>/", views.adresse, name="adresse"),
    path("<int:pk>/bearbeiten/", views.bearbeiten, name="bearbeiten"),
    path("<int:pk>/loeschen/", views.loeschen, name="loeschen"),
    path("<int:pk>/konto-sperren/", views.konto_sperren, name="konto_sperren"),
    path("<int:pk>/konto-entsperren/", views.konto_entsperren, name="konto_entsperren"),
    path("<int:pk>/auskunft/", views.auskunft, name="auskunft"),
    path("<int:pk>/bankdaten/", views.bankdaten, name="bankdaten"),
]
