"""Die zuletzt gewählte Serienbrief-Vorlage bleibt je Stelle und Konto vorgewählt."""

import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.adressen.models import Adresse
from apps.serienbriefe import merken
from apps.serienbriefe.models import Vorlage
from apps.spenden.models import Spende

pytestmark = pytest.mark.django_db


@pytest.fixture
def vorlagen():
    return [Vorlage.objects.create(name=n, betreff=n, text="Guten Tag") for n in ("Eins", "Zwei")]


def test_merken_je_ort_und_konto(admin, vorlagen, benutzer_mit_rolle):
    eins, zwei = vorlagen
    assert merken.gemerkt(admin, "dank") == "" and merken.vorlage(admin, "dank", eins) == eins
    merken.merken(admin, "dank", zwei)
    merken.merken(admin, "einladung", str(eins.pk))
    admin.refresh_from_db()
    assert merken.gemerkt(admin, "dank") == str(zwei.pk)
    assert merken.vorlage(admin, "einladung") == eins
    # ein anderes Konto und eine andere Stelle wissen davon nichts
    assert merken.gemerkt(benutzer_mit_rolle("andere", "Büro"), "dank") == ""
    assert merken.gemerkt(admin, "sonderaktion") == ""
    # ausdrücklich „ohne“ gilt auch – statt der Vorgabe
    merken.merken(admin, "dank", None)
    assert merken.gemerkt(admin, "dank") == merken.OHNE
    assert merken.vorlage(admin, "dank", eins) is None
    # Unsinn wird nicht gemerkt; eine gelöschte Vorlage ist vergessen
    merken.merken(admin, "dank", "x")
    assert merken.gemerkt(admin, "dank") == merken.OHNE
    eins.delete()
    assert merken.gemerkt(admin, "einladung") == "" and merken.vorlage(admin, "einladung") is None


def test_serienbrief_und_einladung(admin_client, admin, vorlagen):
    eins, zwei = vorlagen
    erstellen = reverse("serienbriefe:erstellen")
    daten = {"vorlage": zwei.pk, "quelle": ["mitglieder"], "versandart": "brief",
             "jahr": 2026, "schritt": "vorschau"}  # fmt: skip
    assert admin_client.post(erstellen, daten).status_code == 200
    html = admin_client.get(erstellen).content.decode()
    assert f'<option value="{zwei.pk}" selected>' in html
    # die Einladung zur Versammlung merkt ihre eigene Vorlage
    admin_client.get(erstellen, {"vorlage": eins.pk, "quelle": "mitglieder", "ort": "einladung"})
    admin.refresh_from_db()
    assert merken.gemerkt(admin, "einladung") == str(eins.pk)
    assert merken.gemerkt(admin, "serienbrief") == str(zwei.pk)
    html = admin_client.get(reverse("mitglieder:versammlung")).content.decode()
    assert f'<option value="{eins.pk}" selected>' in html


def test_sonderaktion_pdf(admin_client, admin, vorlagen):
    from apps.ausgabe.models import Sonderaktion

    eins, zwei = vorlagen
    heute = dt.date.today()
    aktion = Sonderaktion.objects.create(bezeichnung="Gutscheine", von=heute, bis=heute)
    admin_client.get(reverse("ausgabe:sonderaktion_pdf", args=[aktion.pk]), {"vorlage": zwei.pk})
    html = admin_client.get(reverse("ausgabe:sonderaktion", args=[aktion.pk])).content.decode()
    assert f'<option value="{zwei.pk}" selected>' in html
    admin_client.get(reverse("ausgabe:sonderaktion_pdf", args=[aktion.pk]), {"vorlage": ""})
    admin.refresh_from_db()
    assert merken.gemerkt(admin, "sonderaktion") == merken.OHNE


def test_dankesbrief_zur_bestaetigung(admin_client, admin, vorlagen):
    from apps.spenden.models import SpendenEinstellungen

    e = SpendenEinstellungen.laden()
    e.zwecke = "mildtätiger Zwecke im Sinne des § 53 AO"
    e.finanzamt, e.steuernummer = "Musterstadt", "12/345/67890"
    e.bescheid_vom, e.veranlagungszeitraum = dt.date(2025, 3, 1), "2021 bis 2023"
    e.unterzeichnet_von = "Erika Muster, Kassenwartin"
    e.save()
    eins, zwei = vorlagen
    adresse = Adresse.objects.create(vorname="Erika", nachname="Beispiel", strasse="Weg 1",
                                     plz="12345", ort="Musterstadt")  # fmt: skip
    s = Spende.objects.create(adresse=adresse, datum=dt.date(2026, 5, 2), betrag=Decimal("50"))
    seite = reverse("spenden:versenden", args=[s.pk])
    # ohne Gemerktes: keine Vorgabe-Vorlage → „ohne Dankesbrief“
    assert '<option value="0" selected>' in admin_client.get(seite).content.decode()
    admin_client.get(reverse("spenden:versand_vorschau", args=[s.pk]),
                     {"vorlage": zwei.pk, "weg": "brief"})  # fmt: skip
    assert f'<option value="{zwei.pk}" selected>' in admin_client.get(seite).content.decode()
    # viele Bestätigungen und die Dankesbriefe merken für sich
    admin.refresh_from_db()
    assert merken.gemerkt(admin, "spende-geld") == str(zwei.pk)
    assert merken.gemerkt(admin, "sammel-brief") == "" and merken.gemerkt(admin, "dank") == ""


def test_dankesbriefe_zeigen_die_letzte_wahl(admin_client, admin, vorlagen):
    eins, zwei = vorlagen
    merken.merken(admin, "dank", zwei)
    html = admin_client.get(reverse("spenden:dank")).content.decode()
    assert f'<option value="{zwei.pk}" selected>' in html


def test_schon_das_waehlen_wird_gemerkt(admin_client, admin, vorlagen):
    """Wer im Auswahlmenü wählt und die Seite verlässt, ohne den Knopf zu drücken, findet die
    Wahl beim nächsten Mal wieder."""
    eins, zwei = vorlagen
    merken_url = reverse("serienbriefe:vorlage_merken")
    html = admin_client.get(reverse("mitglieder:versammlung")).content.decode()
    assert f'data-vorlage-merken="{merken_url}" data-ort="einladung"' in html
    assert (
        admin_client.post(merken_url, {"ort": "einladung", "vorlage": zwei.pk}).status_code == 204
    )
    html = admin_client.get(reverse("mitglieder:versammlung")).content.decode()
    assert f'<option value="{zwei.pk}" selected>' in html
    # „ohne“ gilt auch; Unbekanntes wird abgewiesen bzw. nicht gemerkt
    assert admin_client.post(merken_url, {"ort": "sonderaktion", "vorlage": ""}).status_code == 204
    admin.refresh_from_db()
    assert merken.gemerkt(admin, "sonderaktion") == merken.OHNE
    assert admin_client.post(merken_url, {"ort": "irgendwo", "vorlage": zwei.pk}).status_code == 404
    assert admin_client.post(merken_url, {"ort": "dank", "vorlage": "x"}).status_code == 404
    admin_client.post(merken_url, {"ort": "dank", "vorlage": 999999})
    admin.refresh_from_db()
    assert merken.gemerkt(admin, "dank") == ""
    assert admin_client.get(merken_url).status_code == 405
    from django.test import Client

    fremd = Client()  # nicht angemeldet
    assert fremd.post(merken_url, {"ort": "dank", "vorlage": zwei.pk}).status_code == 302
    # die Felder der übrigen Stellen sind angeschlossen
    for name, ort in (("serienbriefe:erstellen", "serienbrief"), ("spenden:dank", "dank")):
        assert f'data-ort="{ort}"' in admin_client.get(reverse(name)).content.decode()
