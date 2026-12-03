"""„Zuordnung ändern“ ist Teil der Seite „ändern“ eines Umsatzes – in der Liste nur ein Knopf."""

import datetime as dt
from decimal import Decimal as D

import pytest
from django.urls import reverse

from apps.adressen.models import Adresse
from apps.bank import spenden as bankspenden
from apps.bank.models import Bankkonto, Bankzugang, Umsatz
from apps.core.models import TafelEinstellungen
from apps.konten import rollen

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def modul_an():
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()


@pytest.fixture
def uebernommen(admin_user):
    zugang = Bankzugang.objects.create(benutzer=admin_user, name="Musterbank", blz="12345678")
    konto = Bankkonto.objects.create(zugang=zugang, aq_id="1", bezeichnung="Giro")
    u = Umsatz.objects.create(schluessel="a", konto=konto, datum=dt.date(2026, 12, 1),
                              betrag=D("25"), name="Erika Beispiel", zweck="Spende")  # fmt: skip
    erika = Adresse.objects.create(art="person", vorname="Erika", nachname="Beispiel")
    bankspenden.uebernehmen(u, erika, "Karla Kasse")
    u.refresh_from_db()
    return u


def test_liste_hat_nur_den_knopf_aendern(admin_client, uebernommen):
    html = admin_client.get(reverse("bank:umsaetze"), {"stand": "spende"}).content.decode()
    assert "Zuordnung ändern" not in html
    assert reverse("bank:loesen", args=[uebernommen.pk]) not in html
    assert (
        'class="knopf knopf-zweitrangig knopf-klein" href="'
        + reverse("bank:umsatz_aendern", args=[uebernommen.pk])
        in html
    )


def test_aendern_zeigt_die_zuordnung(admin_client, uebernommen):
    html = admin_client.get(reverse("bank:umsatz_aendern", args=[uebernommen.pk])).content.decode()
    assert (
        'id="zuordnung"' in html and "Erika Beispiel" in html and "Nur die Zuordnung lösen" in html
    )
    # die Knöpfe schicken an die bisherige Aktion
    assert f'action="{reverse("bank:loesen", args=[uebernommen.pk])}"' in html


def test_ohne_recht_keine_knoepfe(client, anmelden, benutzer_mit_rolle, uebernommen):
    from apps.konten.models import Rolle

    rolle = Rolle.objects.get(gruppe__name=rollen.BUERO)
    rolle.rechte = ["bank.umsaetze"]  # ohne spenden.erfassen
    rolle.save()
    anmelden(client, benutzer_mit_rolle("bea", rollen.BUERO))
    html = client.get(reverse("bank:umsatz_aendern", args=[uebernommen.pk])).content.decode()
    assert "als Spende übernommen" in html and "Nur die Zuordnung lösen" not in html


def test_name_fuehrt_zum_spender(admin_client, uebernommen):
    html = admin_client.get(reverse("bank:umsaetze"), {"stand": "spende"}).content.decode()
    adresse = reverse("adressen:adresse", args=[uebernommen.spende.adresse_id])
    assert f'href="{adresse}"' in html
    assert reverse("spenden:bearbeiten", args=[uebernommen.spende_id]) not in html
