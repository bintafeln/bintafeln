"""„Umsatz als Spende übernehmen“: Im Adressbuch suchen – beim Tippen und mit Umlauten in jeder
Schreibweise der Bank (ü, ue oder nur u)."""

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.adressen.models import Adresse
from apps.bank import spenden as bankspenden
from apps.bank.models import Umsatz
from apps.core.models import TafelEinstellungen

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def modul_an():
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()


def test_umlaute_in_jeder_schreibweise():
    mueller = Adresse.objects.create(art="person", vorname="Jörg", nachname="Müller")
    baer = Adresse.objects.create(art="person", vorname="Käthe", nachname="Bär")
    for schreibung in ("Müller", "MUELLER", "MULLER", "muller jorg", "Mueller, Joerg"):
        assert bankspenden.nach_namen(schreibung) == [mueller], schreibung
    for schreibung in ("Käthe", "KAETHE", "KATHE"):
        assert bankspenden.nach_namen(schreibung) == [baer], schreibung
    # im Adressbuch ohne Umlaut, bei der Bank mit
    schroder = Adresse.objects.create(art="person", vorname="Ole", nachname="Schroder")
    assert bankspenden.nach_namen("Schröder") == [schroder]
    assert bankspenden.nach_namen("Meier") == []


def test_suche_beim_tippen(admin_client):
    Adresse.objects.create(art="person", vorname="Jörg", nachname="Müller")
    u = Umsatz.objects.create(schluessel="s1", datum=timezone.localdate(), betrag=20,
                              name="Unbekannt", zweck="Spende")  # fmt: skip
    seite = reverse("bank:spende", args=[u.pk])
    html = admin_client.get(seite).content.decode()
    # das Suchfeld sucht von selbst (htmx), nur der Trefferbereich wird ausgetauscht
    assert 'hx-target="#ergebnis"' in html and 'id="ergebnis"' in html
    html = admin_client.get(seite, {"q": "MULLER"}).content.decode()
    assert "Jörg Müller" in html
