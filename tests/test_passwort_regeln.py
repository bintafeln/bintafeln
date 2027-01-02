"""Passwort-Bedingungen unter dem Feld: Sie folgen den Prüfungen des Servers. Erfundene Daten."""

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from apps.konten import passwort_regeln

ALLE = ["laenge", "nicht-nur-zahlen", "leerzeichen", "aehnlich", "haeufig"]


def test_bedingungen_folgen_den_einstellungen(settings):
    benutzer = get_user_model()(username="erika.muster", first_name="Erika")
    regeln, daten = passwort_regeln.bedingungen(benutzer)
    assert [r["art"] for r in regeln] == ALLE
    assert regeln[0]["text"] == "Mindestens 10 Zeichen"
    assert daten["angaben"] == ["erika.muster", "Erika"]
    assert "qwertyuiop" in daten["haeufige"] and "password" not in daten["haeufige"]  # zu kurz

    settings.AUTH_PASSWORD_VALIDATORS = [
        {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
         "OPTIONS": {"min_length": 14}}]  # fmt: skip
    regeln, daten = passwort_regeln.bedingungen(benutzer)
    assert [(r["art"], r["min"]) for r in regeln] == [("laenge", 14)] and daten == {}


def _arten(antwort):
    html = antwort.content.decode()
    assert antwort.status_code == 200
    return [a for a in [*ALLE, "gleich"] if f'data-regel="{a}"' in html]


@pytest.mark.django_db
def test_auf_allen_seiten_mit_neuem_passwort(client, admin, anmelden):
    from apps.kunden.models import Ausgabestelle

    link = reverse("konten:passwort_setzen", args=[
        urlsafe_base64_encode(force_bytes(admin.pk)),
        default_token_generator.make_token(admin)])  # fmt: skip
    assert _arten(client.get(link, follow=True)) == [*ALLE, "gleich"]
    anmelden(client, admin)
    assert _arten(client.get(reverse("konten:passwort_aendern"))) == [*ALLE, "gleich"]
    # Konto einer Ausgabestelle: bewusst ohne Passwort-Regeln, nur ohne Leerzeichen
    stelle = Ausgabestelle.objects.create(name="Musterecke")
    antwort = client.get(reverse("konten:stelle", args=[stelle.pk]))
    assert _arten(antwort) == ["leerzeichen", "gleich"]
    assert "Frei wählbar" in antwort.content.decode()


@pytest.mark.django_db
def test_ersteinrichtung(client):
    antwort = client.get(reverse("core:einrichtung"))
    assert _arten(antwort) == [*ALLE, "gleich"]
    assert 'data-angaben-aus="id_username id_email"' in antwort.content.decode()
