"""„Dienstpläne und Touren → Touren heute“: Beim Überfahren einer Tourkarte stehen ihre
Stationen der Reihe nach mit Name und Straße. Alle Daten sind erfunden."""

import pytest
from django.urls import reverse

from apps.touren import ablauf
from tests.test_touren_touren import heute_tour, station  # noqa: F401

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def modul(db):
    from apps.core.models import TafelEinstellungen

    e = TafelEinstellungen.laden()
    e.module = sorted({*e.module, "touren", "fahrdienst"})
    e.save()


def test_stationen_der_tour_im_popup(admin_client, heute_tour):  # noqa: F811
    t = heute_tour["tour"]
    zweite = station("n2")
    zweite.strasse, zweite.hausnummer = "Lindenweg", "7"
    zweite.save()
    ablauf.halt_anhaengen(t, zweite)
    seite = admin_client.get(reverse("touren:heute")).content.decode()
    popup = seite.split('class="tour-popup"', 1)[1].split("</div>", 1)[0]
    erste = t.halte.first().station
    assert "Stationen der Nordtour" in popup
    assert popup.index(erste.name) < popup.index(zweite.name)  # in Fahrtreihenfolge
    assert "Lindenweg 7" in popup


def test_ohne_stationen_kein_popup(admin_client, heute_tour):  # noqa: F811
    heute_tour["tour"].halte.all().delete()
    seite = admin_client.get(reverse("touren:heute")).content.decode()
    assert 'class="tour-popup"' not in seite
