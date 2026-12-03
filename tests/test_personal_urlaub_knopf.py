"""Seite einer Person: Urlaub wird über einen Knopf oben im Abschnitt „Urlaub“ eingetragen, nicht
über eine kleine Zeile unter der Tabelle. Alle Daten sind erfunden."""

import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db


def test_knopf_steht_oben_im_abschnitt_urlaub(admin_client, benutzer_mit_rolle):
    from apps.konten import rollen

    kim = benutzer_mit_rolle("kim", rollen.BUERO)
    html = admin_client.get(reverse("personal:person", args=[kim.pk])).content.decode()
    knopf = '<summary class="knopf">Urlaub oder Krankheit eintragen</summary>'
    assert knopf in html
    abschnitt = html[html.index("<h2>Urlaub ") :]
    # gleich unter der Überschrift, vor den Zahlen und der Liste der Abwesenheiten
    assert abschnitt.index(knopf) < abschnitt.index("Resturlaub") < abschnitt.index("Abwesenheiten")
    # das Formular dahinter ist dasselbe wie bisher
    assert reverse("personal:abwesenheit_neu", args=[kim.pk]) in abschnitt
