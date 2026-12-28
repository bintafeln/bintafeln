"""Beispieldateien neben den Einlese-Seiten: Jede lässt sich von ihrer Seite auch einlesen."""

import pytest
from django.test import Client
from django.urls import reverse

from apps.core import beispieldatei

pytestmark = pytest.mark.django_db


def _datei(kennung) -> bytes:
    return beispieldatei.beispiel(kennung).erzeugen()


def test_dauerspender_laesst_sich_lesen():
    from apps.adressen import abos

    liste = abos.lesen(_datei("dauerspender"))
    assert len(liste.zeilen) == 4  # je Rhythmus eine Zeile
    assert {z.name for z in liste.zeilen} == {"Beispiel, Erika"}


def test_spenden_laesst_sich_pruefen():
    from apps.spenden import importieren

    bericht = importieren.pruefen(importieren.text_lesen(_datei("spenden")))
    assert not bericht.unbekannte_spalten and not bericht.fehler and len(bericht.spenden) == 1


def test_stationen_und_stationsfolgen():
    from apps.touren import importieren, importieren_touren

    bericht = importieren.pruefen(importieren.text_lesen(_datei("stationen")))
    assert not bericht.unbekannte_spalten and not bericht.fehler and len(bericht.neu) == 1
    assert _datei("tourstationen").decode("utf-8-sig").splitlines()[0] == ";".join(
        importieren_touren.SPALTEN
    )
    assert len(_datei("tourstationen").decode("utf-8-sig").splitlines()) == 2


def test_kontoumsaetze_lassen_sich_lesen():
    from apps.bank import kasse

    v = kasse.lesen("beispiel-kontoumsaetze.xlsx", _datei("kontoumsaetze"))
    assert len(v.zeilen) == 1 and not v.fehler


def test_daten_importieren_je_ziel_eine_datei_die_sich_zuordnen_laesst():
    from apps.datenimport import lesen, zuordnung
    from apps.datenimport.ziele import ZIELE

    for z in ZIELE.values():
        tabellen = lesen.lesen(f"beispiel-{z.kennung}.xlsx", _datei(z.beispiel))
        assert len(tabellen) == len(z.arten())
        for tabelle, art in zip(tabellen, z.arten(), strict=True):
            assert len(tabelle.zeilen) == 2, (z.kennung, art.schluessel)  # Kopf und eine Zeile
            vorschlag = zuordnung.vorschlagen(tabelle.zeilen[0], art)
            pflicht = {f.schluessel for f in art.felder if f.pflicht}
            assert pflicht <= set(vorschlag), (z.kennung, art.schluessel)


def test_herunterladen_nur_mit_recht(admin_client, client, benutzer_mit_rolle, anmelden):
    antwort = admin_client.get(reverse("core:beispieldatei", args=["spenden"]))
    assert antwort.status_code == 200 and "beispiel-spenden.csv" in antwort["Content-Disposition"]
    assert (
        admin_client.get(reverse("core:beispieldatei", args=["gibt-es-nicht"])).status_code == 403
    )
    fremd = Client()
    anmelden(fremd, benutzer_mit_rolle("helferin", "Verteilung"))
    assert fremd.get(reverse("core:beispieldatei", args=["spenden"])).status_code == 403
    # der Knopf steht auf den Seiten
    from apps.core.models import TafelEinstellungen

    t = TafelEinstellungen.laden()
    t.module = [*(t.module or []), "touren"]
    t.save()
    for name, kennung in (("spenden:importieren", "spenden"), ("touren:importieren", "stationen"),
                          ("touren:touren_importieren", "tourstationen"),
                          ("adressen:dauerspender_einlesen", "dauerspender"),
                          ("datenimport:start", "import-adressen")):  # fmt: skip
        seite = admin_client.get(reverse(name)).content.decode()
        assert reverse("core:beispieldatei", args=[kennung]) in seite, name
