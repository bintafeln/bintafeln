"""Warteliste: Bei gestrichenen Anträgen steht im Status, wann gestrichen wurde."""

import datetime as dt

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.antraege.models import Antrag
from apps.core.models import TafelEinstellungen
from apps.warteliste import ablauf
from apps.warteliste.models import Wartestand

pytestmark = pytest.mark.django_db
S = Wartestand.Status


@pytest.fixture
def modul_an(admin):
    t = TafelEinstellungen.laden()
    t.module = ["warteliste"]
    t.save()


def _gestrichen(vor_tagen: int) -> Antrag:
    a = Antrag.objects.create(vorname="Erika", nachname="Beispiel")
    ablauf.wartestaende_anlegen()
    stand = Wartestand.objects.get(antrag=a)
    ablauf.status_setzen(stand, S.GESTRICHEN, "Büro")
    Wartestand.objects.filter(pk=stand.pk).update(
        geaendert_am=timezone.now() - dt.timedelta(days=vor_tagen)
    )
    return a


def test_liste_zeigt_datum_der_streichung(admin_client, modul_an):
    _gestrichen(vor_tagen=5)
    tag = timezone.localdate() - dt.timedelta(days=5)
    seite = admin_client.get(reverse("warteliste:liste"), {"status": S.GESTRICHEN})
    assert f"gestrichen am {tag:%d.%m.%Y}" in seite.content.decode()


def test_antragsseite_zeigt_datum_der_streichung(admin_client, modul_an):
    a = _gestrichen(vor_tagen=2)
    tag = timezone.localdate() - dt.timedelta(days=2)
    seite = admin_client.get(reverse("antraege:antrag", args=[a.pk])).content.decode()
    assert f"gestrichen am {tag:%d.%m.%Y}" in seite


def test_andere_status_ohne_datum(admin_client, modul_an):
    Antrag.objects.create(vorname="Max", nachname="Muster")
    seite = admin_client.get(reverse("warteliste:liste")).content.decode()
    assert "Muster" in seite and " am " not in seite.split('class="status wl-')[1].split("<")[0]
