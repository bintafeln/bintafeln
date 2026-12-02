"""Barkasse (ADR 0210): Kategorie als Vorgabe für neue Buchungen (z. B. Fahrgeld) und Namen aus
dem Adressbuch als Vorschlag bei „Von / An“."""

import datetime as dt
from decimal import Decimal as D

import pytest
from django.db import connection
from django.urls import reverse
from django.utils import timezone

from apps.adressen.models import Adresse
from apps.bank.models import Bankkonto, Kategorie, Umsatz
from apps.core.models import TafelEinstellungen
from apps.konten import rollen

pytestmark = pytest.mark.django_db
GESTERN = timezone.localdate() - dt.timedelta(days=1)


@pytest.fixture(autouse=True)
def modul_an():
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()


@pytest.fixture
def barkasse():
    return Bankkonto.objects.create(
        bezeichnung="Barkasse", stand_von_hand=D("100"), stand_von_hand_am=GESTERN,
        standard_kategorie=Kategorie.objects.get(name="Fahrgeld"),
    )  # fmt: skip


def test_fahrgeld_gibt_es_und_ist_vorgewaehlt(admin_client, barkasse):
    fahrgeld = Kategorie.objects.get(name="Fahrgeld")
    html = admin_client.get(reverse("bank:kasse_buchung", args=[barkasse.pk])).content.decode()
    assert f'<option value="{fahrgeld.pk}" selected>Fahrgeld</option>' in html
    # eine andere Kategorie lässt sich trotzdem wählen
    miete = Kategorie.objects.get(name="Miete")
    admin_client.post(reverse("bank:kasse_buchung", args=[barkasse.pk]), {
        "datum": GESTERN.strftime("%d.%m.%Y"), "richtung": "aus", "betrag": "50",
        "name": "Vermieter", "zweck": "Lager", "kategorie": miete.pk})  # fmt: skip
    u = Umsatz.objects.get()
    assert u.kategorie == miete
    # beim Ändern steht die Kategorie der Buchung da, nicht die Vorgabe
    html = admin_client.get(reverse("bank:kasse_buchung_aendern", args=[u.pk])).content.decode()
    assert f'<option value="{miete.pk}" selected>Miete</option>' in html


def test_vorgabe_je_konto_einstellen(admin_client, barkasse):
    url = reverse("bank:konto_stand", args=[barkasse.pk])
    assert "Kategorie neuer Buchungen" in admin_client.get(url).content.decode()
    admin_client.post(url, {"bezeichnung": "Barkasse", "stand_von_hand": "100,00",
                            "stand_von_hand_am": GESTERN.strftime("%d.%m.%Y"),
                            "standard_kategorie": ""})  # fmt: skip
    barkasse.refresh_from_db()
    assert barkasse.standard_kategorie is None
    html = admin_client.get(reverse("bank:kasse_buchung", args=[barkasse.pk])).content.decode()
    assert '<option value="" selected>–</option>' in html


def test_namen_aus_dem_adressbuch(admin_client, barkasse):
    Adresse.objects.create(art="person", vorname="Erika", nachname="Müller-Beispiel")
    Adresse.objects.create(art="organisation", organisation="Musterladen Müllheim")
    Adresse.objects.create(art="person", vorname="Max", nachname="Probe")
    namen = reverse("bank:kasse_namen")
    html = admin_client.get(reverse("bank:kasse_buchung", args=[barkasse.pk])).content.decode()
    assert f'hx-get="{namen}"' in html and '<datalist id="kasse-namen">' in html
    assert admin_client.get(namen, {"name": "Mü"}).content == b""  # erst ab drei Buchstaben
    antwort = admin_client.get(namen, {"name": "mul"}).content.decode()  # ü = u
    assert antwort.count("<option") == 2 and "Probe" not in antwort
    assert 'value="Müller-Beispiel, Erika"' in antwort or "Erika Müller-Beispiel" in antwort
    # ein Name, den es nicht gibt, lässt sich trotzdem buchen
    admin_client.post(reverse("bank:kasse_buchung", args=[barkasse.pk]), {
        "datum": GESTERN.strftime("%d.%m.%Y"), "richtung": "ein", "betrag": "5",
        "name": "Jemand Neues", "zweck": "Fahrgeld November"})  # fmt: skip
    assert Umsatz.objects.get().name == "Jemand Neues"


def test_namen_nur_mit_recht_aufs_adressbuch(client, benutzer_mit_rolle, anmelden, recht_geben,
                                             recht_nehmen, barkasse):  # fmt: skip
    recht_geben(rollen.BUERO, "bank.umsaetze", "bank.kasse")
    recht_nehmen(rollen.BUERO, "adressen.sehen")
    anmelden(client, benutzer_mit_rolle("bo", rollen.BUERO))
    assert client.get(reverse("bank:kasse_namen"), {"name": "Probe"}).status_code == 403
    html = client.get(reverse("bank:kasse_buchung", args=[barkasse.pk])).content.decode()
    assert "hx-get" not in html.split('name="name"')[1].split(">")[0]


def test_migration_ordnet_alte_buchungen_ein():
    """Buchungen mit „Fahrgeld“ im Verwendungszweck bekommen die Kategorie – ohne eine vorhandene
    Kategorie oder eine Spende anzufassen."""
    import importlib

    from django.apps import apps

    fahrgeld = Kategorie.objects.get(name="Fahrgeld")
    miete = Kategorie.objects.get(name="Miete")
    konto = Bankkonto.objects.create(bezeichnung="Kasse")
    editor = connection.schema_editor()  # die Migration lässt darüber die Verweise prüfen

    def umsatz(schluessel, zweck, **mehr):
        return Umsatz.objects.create(schluessel=schluessel, datum=GESTERN, betrag=D("12"),
                                     zweck=zweck, **mehr)  # fmt: skip

    offen = umsatz("a", "FAHRGELD Oktober")
    anders = umsatz("b", "Fahrgeld und Miete", kategorie=miete, stand="uebergangen")
    spende = umsatz("c", "Spende statt Fahrgeld", stand="spende")
    fremd = umsatz("d", "Einkauf")
    importlib.import_module("apps.bank.migrations.0019_fahrgeld").fahrgeld(apps, editor)
    for u in (offen, anders, spende, fremd, konto):
        u.refresh_from_db()
    assert (offen.kategorie, offen.stand) == (fahrgeld, "uebergangen")
    assert anders.kategorie == miete and spende.kategorie is None and fremd.kategorie is None
    assert konto.standard_kategorie == fahrgeld
    fahrgeld.delete()  # fehlt die Kategorie, legt die Migration sie an
    importlib.import_module("apps.bank.migrations.0019_fahrgeld").fahrgeld(apps, editor)
    assert Kategorie.objects.filter(name="Fahrgeld").count() == 1
