"""„Dienstpläne und Touren → Touren heute“: Wer nicht mitfährt, öffnet eine Tour zum Ansehen –
auch mit dem Recht, die Besetzung zu ändern, kommt nicht erst die Frage „Seid ihr …?“.
Alle Daten sind erfunden."""

import pytest
from django.urls import reverse

from tests.test_touren_touren import heute_tour  # noqa: F401

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def modul(db):
    from apps.core.models import TafelEinstellungen

    e = TafelEinstellungen.laden()
    e.module = sorted({*e.module, "touren", "fahrdienst"})
    e.save()


def test_buero_sieht_die_tour_ohne_frage(admin_client, heute_tour):  # noqa: F811
    t = heute_tour["tour"]
    antwort = admin_client.get(reverse("touren:fahren", args=[t.pk]))
    assert antwort.status_code == 200
    seite = antwort.content.decode()
    assert "Nordtour" in seite and "Besetzung noch nicht bestätigt" in seite
    # bestätigen kann das Büro weiterhin – über den Verweis auf der Seite
    start = reverse("touren:start", args=[t.pk])
    assert f'href="{start}"' in seite
    assert "Seid ihr Fritz Probe und Paula Probe?" in admin_client.get(start).content.decode()


def test_wer_mitfaehrt_wird_weiter_gefragt(client, anmelden, heute_tour):  # noqa: F811
    t = heute_tour["tour"]
    anmelden(client, heute_tour["fritz"].konto)
    antwort = client.get(reverse("touren:fahren", args=[t.pk]))
    assert antwort.status_code == 302 and antwort.url == reverse("touren:start", args=[t.pk])


def test_andere_fahrer_sehen_die_tour(client, anmelden, heute_tour):  # noqa: F811
    t = heute_tour["tour"]
    anmelden(client, heute_tour["klaus"].konto)  # fährt heute nicht mit
    seite = client.get(reverse("touren:fahren", args=[t.pk]))
    assert seite.status_code == 200
    assert reverse("touren:start", args=[t.pk]) not in seite.content.decode()
