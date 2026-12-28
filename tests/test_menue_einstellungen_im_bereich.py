"""Einstellungen stehen bei ihrem Bereich (ADR 0218): Jeder Hauptbereich hat unten einen eigenen,
zugeklappten Abschnitt „Einstellungen“; unter dem Hauptbereich „Einstellungen“ bleibt nur, was
kein Gegenstück im Menü hat."""

import pytest
from django.conf import settings
from django.test import RequestFactory
from django.urls import reverse

from apps.core.menue import menue
from apps.core.models import TafelEinstellungen

pytestmark = pytest.mark.django_db


def _menue(benutzer, pfad="/", module=None):
    if module is not None:
        t = TafelEinstellungen.laden()
        t.module = list(module)
        t.save()
        benutzer.__dict__.pop("_bintafeln_rechte", None)
    anfrage = RequestFactory().get(pfad)
    anfrage.user = benutzer
    return {b["titel"]: b for b in menue(anfrage)}


def _teile(bereich):
    teile = bereich.get("gruppen") or bereich.get("abschnitte") or []
    return {t["titel"]: [e["titel"] for e in t["eintraege"]] for t in teile}


def test_jeder_bereich_hat_seine_einstellungen_zuletzt(admin):
    alle = [m.rsplit(".", 1)[-1] for m in settings.BINTAFELN_MODULE]
    b = _menue(admin, module=alle)
    for name in ("Ausgabestelle", "Dienstpläne und Touren", "Gebäude", "Kunden",
                 "Anträge und Warteliste", "Verein", "Finanzen",
                 "Statistik und Listen"):  # fmt: skip
        assert list(_teile(b[name]))[-1] == "Einstellungen", name
    assert list(_teile(b["Einstellungen"])) == [
        "Systemsteuerung",
        "Monitore",
        "Protokolle",
    ]
    # Schließzeiten sind laufende Arbeit: direkt im Bereich, nicht unter „Einstellungen“ (ADR 0289)
    assert "Schließzeiten" in _teile(b["Ausgabestelle"])[""]
    assert "Zusätzliche Ausgaben" in _teile(b["Ausgabestelle"])["Einstellungen"]
    assert "Kundenausweis" in _teile(b["Kunden"])["Einstellungen"]
    assert _teile(b["Anträge und Warteliste"])["Einstellungen"] == [
        "Anträge",
        "Warteliste und Einladungen",
    ]


def test_team_einstellungen_stehen_in_den_einstellungen_des_vereins(admin):
    verein = _teile(_menue(admin)["Verein"])
    assert "Rollen und Rechte" not in verein["Team"]
    assert verein["Einstellungen"] == ["Adresskategorien", "Mitglieder", "Rollen und Rechte",
                                       "Wer darf was?", "Fristen und Dokumente",
                                       "Arbeitszeiterfassung"]  # fmt: skip


def test_sonderaktionen_und_korrekturwuensche_direkt_unter_ausgabestelle(admin):
    ausgabe = _teile(_menue(admin)["Ausgabestelle"])
    assert {"Sonderaktionen", "Korrekturwünsche"} <= set(ausgabe[""])
    assert not {"Sonderaktionen", "Korrekturwünsche"} & set(ausgabe["Einstellungen"])


def test_abschnitt_ist_zu_bis_man_dort_ist(admin):
    kunden = _menue(admin, reverse("kunden:notizen"))["Kunden"]
    assert kunden["offen"]
    assert [a["titel"] for a in kunden["abschnitte"] if a.get("offen")] == [""]
    b = _menue(admin, reverse("kunden:liste", args=["sonderausgaben"]))
    assert not b["Einstellungen"]["offen"]
    offen = [a["titel"] for a in b["Ausgabestelle"]["abschnitte"] if a.get("offen")]
    assert offen == ["Einstellungen"]


def test_ohne_recht_kein_abschnitt(benutzer_mit_rolle):
    from apps.konten import rollen

    b = _menue(benutzer_mit_rolle("anton", rollen.AUSGABESTELLE))
    assert "Einstellungen" not in b
    assert "Einstellungen" not in _teile(b["Ausgabestelle"])


def test_jede_adresse_nur_einmal(admin):
    alle = [m.rsplit(".", 1)[-1] for m in settings.BINTAFELN_MODULE]
    b = _menue(admin, module=alle)
    urls = [e["url"] for x in b.values() for e in x["eintraege"] if not e.get("extern")]
    # einzige Ausnahme: die eine Seite der Schließzeiten, von der Ausgabestelle und von den
    # Touren aus erreichbar (ADR 0289)
    doppelt = sorted({u for u in urls if urls.count(u) > 1})
    assert doppelt == [reverse("touren:schliesszeiten")]


def test_abschnitt_auf_der_seite_zugeklappt(admin_client):
    seite = admin_client.get(reverse("core:start")).content.decode()
    assert seite.count("<summary>Einstellungen</summary>") == 7
    assert '<details class="menue-gruppe" name="menue-gruppe" open>' not in seite


def test_kunden_stehen_direkt_unter_der_ausgabestelle(admin):
    alle = [m.rsplit(".", 1)[-1] for m in settings.BINTAFELN_MODULE]
    folge = list(_menue(admin, module=alle))
    i = folge.index("Ausgabestelle")
    assert folge[i + 1 : i + 9] == [
        "Kunden", "Finanzen", "Verein", "Kalender", "Dienstpläne und Touren", "Gebäude",
        "Statistik und Listen", "Anträge und Warteliste",
    ]  # fmt: skip
    # „Post und Formulare“ steht zuletzt, direkt vor den Einstellungen
    assert folge[folge.index("Einstellungen") - 1] == "Post und Formulare"
