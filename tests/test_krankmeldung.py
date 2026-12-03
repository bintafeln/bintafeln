"""Krankmeldung eines Kunden (ADR 0075). Nur erfundene Daten."""

import datetime as dt

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.konten import rollen
from apps.kunden import krankmeldung
from apps.kunden.models import (
    Ausgabestelle,
    Haushalt,
    KundenEinstellungen,
    Kundengruppe,
    Notiz,
    Person,
    fristen_anwenden,
)

pytestmark = pytest.mark.django_db
HEUTE = timezone.localdate()


@pytest.fixture(autouse=True)
def _zeit_fest(monkeypatch):
    # Uhr auf HEUTE 12:00 einfrieren, damit Aufbau (HEUTE) und die Sicht (timezone.localdate() im
    # Server) nicht über Mitternacht auf verschiedene Tage fallen.
    fest = timezone.make_aware(dt.datetime.combine(HEUTE, dt.time(12, 0)))
    monkeypatch.setattr(timezone, "now", lambda: fest)


EMPFANG = reverse("ausgabe:empfang")


@pytest.fixture
def h():
    stelle = Ausgabestelle.objects.create(name="Mitte")
    g = Kundengruppe.objects.create(name="Jeden Tag", ausgabestelle=stelle,
                                    wochentage="Mo, Di, Mi, Do, Fr, Sa, So")  # fmt: skip
    h = Haushalt.objects.create(kundennummer="00042", kundengruppe=g,
                                ausweis_gueltig_bis=HEUTE + dt.timedelta(days=100))  # fmt: skip
    Person.objects.create(haushalt=h, ist_hauptperson=True, vorname="Erika", nachname="Muster")
    return h


@pytest.fixture
def an():
    KundenEinstellungen.objects.update_or_create(pk=1, defaults={"krankmeldung": True})


def test_ausgeschaltet_kein_formular(h, admin_client):
    seite = admin_client.get(reverse("kunden:haushalt", args=["00042"])).content.decode()
    assert "Abwesend melden" not in seite
    daten = {"krank_grund": "krank", "krank_von": HEUTE.isoformat()}
    antwort = admin_client.post(reverse("kunden:krank_neu", args=["00042"]), daten)
    assert antwort.status_code == 403 and not Notiz.objects.exists()


def test_melden_in_der_verwaltung(h, an, admin_client):
    url = reverse("kunden:haushalt", args=["00042"])
    seite = admin_client.get(url).content.decode()
    assert "Abwesend melden" in seite and 'summary class="knopf knopf-vorlage"' in seite
    # Von und Bis sind mit dem heutigen Datum vorbelegt (beide überschreibbar).
    heute_iso = HEUTE.isoformat()
    assert f'name="krank_von" id="krank-von" value="{heute_iso}"' in seite
    assert f'name="krank_bis" id="krank-bis" value="{heute_iso}"' in seite
    bis = HEUTE + dt.timedelta(days=13)
    admin_client.post(reverse("kunden:krank_neu", args=["00042"]), {
        "krank_grund": "reha", "krank_von": HEUTE.isoformat(), "krank_bis": bis.isoformat(),
        "krank_anmerkung": "Tochter holt ab"})  # fmt: skip
    n = Notiz.objects.get()
    assert (n.krank_von, n.krank_bis, n.krank_grund) == (HEUTE, bis, "reha")
    assert n.text == (f"**Krank gemeldet** (Reha) vom {HEUTE:%d.%m.%Y} bis {bis:%d.%m.%Y}.\n"
                      "Tochter holt ab")  # fmt: skip
    assert krankmeldung.aktuelle("00042") == n
    assert 'class="notiz notiz-krank"' in admin_client.get(url).content.decode()


def test_abwesend_nicht_gesundheit_heisst_abwesend(h, an, admin_client):
    """Nicht-Gesundheitsgründe (Urlaub, verhindert, …) heißen „Abwesend“ statt „Krank gemeldet“,
    sonst dieselbe Automatik (ADR 0075)."""
    url = reverse("kunden:haushalt", args=["00042"])
    seite = admin_client.get(url).content.decode()
    assert ">Urlaub<" in seite and ">verhindert<" in seite  # neue Gründe in der Auswahl
    bis = HEUTE + dt.timedelta(days=7)
    admin_client.post(reverse("kunden:krank_neu", args=["00042"]),
                      {"krank_grund": "urlaub", "krank_von": HEUTE.isoformat(),
                       "krank_bis": bis.isoformat()})  # fmt: skip
    n = Notiz.objects.get()
    assert n.krank_grund == "urlaub" and n.abwesenheit_titel == "Abwesend"
    assert n.text == f"**Abwesend** (Urlaub) vom {HEUTE:%d.%m.%Y} bis {bis:%d.%m.%Y}."
    assert krankmeldung.aktuelle("00042") == n  # gleiche Automatik wie bei Krankmeldung
    einlass = admin_client.get(url).content.decode()
    assert "Krank gemeldet" not in einlass  # kein Gesundheits-Wortlaut bei Urlaub


@pytest.mark.parametrize(("daten", "fehler"), [
    ({"krank_grund": "grippe"}, "Bitte einen Grund wählen."),
    ({"krank_von": ""}, "Bitte Beginn und Ende angeben."),
    ({"krank_bis": "2000-01-01"}, "Das Ende liegt vor dem Beginn."),
    ({"krank_bis": "2099-01-01"}, "Höchstens 365 Tage."),
])  # fmt: skip
def test_falsche_angaben(h, an, admin_client, daten, fehler):
    post = {"krank_grund": "krank", "krank_von": HEUTE.isoformat(), **daten}
    antwort = admin_client.post(reverse("kunden:krank_neu", args=["00042"]), post, follow=True)
    assert fehler in antwort.content.decode() and not Notiz.objects.exists()


def test_einlass_zeigt_und_meldet(h, an, client, admin, benutzer_mit_rolle, anmelden):
    anmelden(client, benutzer_mit_rolle("ausgabe", rollen.AUSGABESTELLE))
    seite = client.post(reverse("ausgabe:krank", args=["00042"]),
                        {"krank_grund": "krankenhaus", "krank_von": HEUTE.isoformat()},
                        HTTP_HX_REQUEST="true").content.decode()  # fmt: skip
    assert "Abwesenheit gespeichert." in seite
    assert "<strong>Krank gemeldet</strong> (Krankenhaus)" in seite  # Gesundheitsgrund bleibt
    assert f"bis {HEUTE:%d.%m.%Y}. Abholen darf nur" in seite
    fehler = client.post(reverse("ausgabe:krank", args=["00042"]), {"krank_grund": "x"},
                         HTTP_HX_REQUEST="true").content.decode()  # fmt: skip
    assert "Bitte einen Grund wählen." in fehler


def test_rueckwirkend_eintragen(h, an, admin_client):
    """Auch eine schon vorbei Krankmeldung lässt sich eintragen (z. B. für gestern)."""
    gestern = (HEUTE - dt.timedelta(days=1)).isoformat()
    daten = {"krank_grund": "krank", "krank_von": gestern, "krank_bis": gestern}
    admin_client.post(reverse("kunden:krank_neu", args=["00042"]), daten)
    n = Notiz.objects.get(krank_grund="krank")
    assert krankmeldung.aktuelle("00042") == n


def test_bleibt_nach_dem_ende_bis_der_kunde_wieder_kommt(h, an, admin_client, admin):
    """Das Ende allein löscht nie: Sonst sähe niemand mehr, dass der Kunde entschuldigt gefehlt
    hat. Erst die nächste Abholung ab dem Beginn macht die Meldung überflüssig."""
    from apps.kunden.models import Abholung

    alt = Notiz.objects.create(kundennummer="00042", text="krank", krank_grund="krank",
                               krank_von=HEUTE - dt.timedelta(days=9),
                               krank_bis=HEUTE - dt.timedelta(days=1))  # fmt: skip
    Notiz.objects.create(kundennummer="00042", text="Bringt Bescheid")
    seite = admin_client.get(reverse("kunden:haushalt", args=["00042"])).content.decode()
    assert "Bringt Bescheid" in seite and "notiz-krank" in seite
    assert krankmeldung.aktuelle("00042") == alt
    fristen_anwenden()
    assert Notiz.objects.filter(pk=alt.pk).exists()  # nicht gelöscht, nur weil das Ende vorbei ist
    Abholung.objects.create(haushalt=h, datum=HEUTE)  # der Kunde ist wieder da
    assert krankmeldung.aktuelle("00042") is None
    fristen_anwenden()
    assert not Notiz.objects.filter(pk=alt.pk).exists()
    assert Notiz.objects.filter(text="Bringt Bescheid").exists()


def test_einlass_zeigt_vergangene_als_entschuldigt(
    h, an, client, admin, benutzer_mit_rolle, anmelden
):
    """Am Einlass rückwirkend eintragen; die Meldung steht danach als „entschuldigt“."""
    vorgestern = (HEUTE - dt.timedelta(days=2)).isoformat()
    anmelden(client, benutzer_mit_rolle("ausgabe", rollen.AUSGABESTELLE))
    seite = client.post(reverse("ausgabe:krank", args=["00042"]),
                        {"krank_grund": "krank", "krank_von": vorgestern, "krank_bis": vorgestern},
                        HTTP_HX_REQUEST="true").content.decode()  # fmt: skip
    assert "Abwesenheit gespeichert." in seite
    assert "<strong>Krank gemeldet</strong>" in seite and "entschuldigt" in seite


def test_faellt_weg_wenn_kunde_wieder_kommt(h, an, admin):
    """Kommt der Kunde innerhalb der laufenden Zeit, ist er offenbar nicht mehr krank: Die
    Meldung wird nicht mehr angezeigt und beim täglichen Lauf gelöscht."""
    from apps.kunden.models import Abholung

    n = krankmeldung.melden(h, admin, HEUTE - dt.timedelta(days=2), HEUTE + dt.timedelta(days=5),
                            "krank")  # fmt: skip
    assert krankmeldung.aktuelle("00042") == n
    # Abholung vor dem Beginn zählt nicht.
    Abholung.objects.create(haushalt=h, datum=HEUTE - dt.timedelta(days=4))
    assert krankmeldung.aktuelle("00042") == n
    # Abholung ab dem Beginn hebt die Meldung auf.
    Abholung.objects.create(haushalt=h, datum=HEUTE)
    assert krankmeldung.aktuelle("00042") is None
    fristen_anwenden()
    assert not Notiz.objects.filter(pk=n.pk).exists()
