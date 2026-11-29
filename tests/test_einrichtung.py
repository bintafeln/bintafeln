import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from apps.core.models import TafelEinstellungen

pytestmark = pytest.mark.django_db

DATEN = {
    "tafel_name": "Beispiel-Tafel",
    "username": "erste",
    "email": "erste@example.org",
    "password1": "Sicher-genug-123",
    "password2": "Sicher-genug-123",
}


def test_ohne_admin_wird_zur_einrichtung_umgeleitet(client):
    antwort = client.get("/")
    assert antwort.status_code == 302
    assert antwort.url == reverse("core:einrichtung")


def test_healthz_und_static_bleiben_frei(client):
    assert client.get("/healthz/").status_code == 200


def test_einrichtung_legt_admin_und_tafelnamen_an(client):
    antwort = client.post(reverse("core:einrichtung"), DATEN)
    assert antwort.status_code == 302
    admin = get_user_model().objects.get(username="erste")
    assert admin.is_superuser
    assert admin.groups.filter(name="Admin").exists()
    # Der Admin ist eine Person im Adressbuch (ADR 0097) – sonst fehlt er in Adress-/Drucklisten.
    from apps.adressen.models import Adresse

    adr = Adresse.objects.get(konto=admin)
    assert adr.art == Adresse.Art.PERSON and adr.nachname == "erste"
    assert adr.kategorien.filter(name="Helfer").exists()  # hat eine Rolle
    assert TafelEinstellungen.laden().name == "Beispiel-Tafel"
    # direkt angemeldet; als Admin muss zuerst Zwei-Faktor eingerichtet werden
    antwort = client.get("/")
    assert antwort.status_code == 302
    assert antwort.url == reverse("konten:zwei_faktor_einrichten")


def test_einrichtung_nach_admin_gesperrt(admin_client, client):
    assert client.get(reverse("core:einrichtung")).status_code == 404
    assert client.post(reverse("core:einrichtung"), DATEN).status_code == 404
    assert get_user_model().objects.filter(username="erste").count() == 0


def test_einrichtung_prueft_passwoerter(client):
    falsch = {**DATEN, "password2": "anders-anders-123"}
    antwort = client.post(reverse("core:einrichtung"), falsch)
    assert antwort.status_code == 200
    assert "stimmen nicht überein" in antwort.content.decode()

    schwach = {**DATEN, "password1": "123", "password2": "123"}
    antwort = client.post(reverse("core:einrichtung"), schwach)
    assert antwort.status_code == 200
    assert not get_user_model().objects.exists()


def test_einrichtung_zu_sobald_es_ein_konto_gibt(client, django_user_model):
    django_user_model.objects.create_user(username="Erste", password="x")
    assert client.post(reverse("core:einrichtung"), DATEN).status_code == 404


def test_zweiter_check_in_transaktion(client, monkeypatch):
    """Legt ein paralleler Request zwischen Formularprüfung und Sperre einen Admin an,
    bricht die Einrichtung ab."""
    from apps.core import views

    aufrufe = iter([False, True])
    monkeypatch.setattr(views, "admin_existiert", lambda: next(aufrufe))
    antwort = client.post(reverse("core:einrichtung"), DATEN)
    assert antwort.status_code == 404
    assert not get_user_model().objects.filter(username="erste").exists()


def test_einrichtung_bleibt_zu_wenn_das_erste_konto_gesperrt_ist(client, admin):
    """Die Ersteinrichtung öffnet sich nicht wieder, nur weil das zuerst angelegte Konto gesperrt
    wurde – sonst könnte jeder Besucher einen neuen Admin anlegen."""
    admin.is_active = False
    admin.save(update_fields=["is_active"])
    assert client.get(reverse("core:einrichtung")).status_code == 404
    assert client.post(reverse("core:einrichtung"), DATEN).status_code == 404
    assert not get_user_model().objects.filter(username="erste").exists()
    assert client.get("/").url != reverse("core:einrichtung")


def test_admin_rolle_nicht_selbst_nehmen_ueber_das_adressbuch(django_user_model):
    from django.contrib.auth.models import Group

    from apps.konten import rollen, verwaltung

    zweite = django_user_model.objects.create_user(username="zweite", password="x")
    zweite.groups.add(Group.objects.get(name=rollen.ADMIN))
    with pytest.raises(verwaltung.VerwaltungsFehler):
        verwaltung.rollen_setzen(zweite, zweite, [])
    assert rollen.ist_admin(zweite)
