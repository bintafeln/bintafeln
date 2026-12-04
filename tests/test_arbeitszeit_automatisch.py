"""Automatische Arbeitszeiterfassung am Arbeitsort (ADR 0231). Nur Dokumentationsadressen
(203.0.113.0/24, 198.51.100.0/24, 2001:db8::/32) – nie eine echte Adresse."""

import datetime as dt

import pytest
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from apps.konten import rollen
from apps.personal import arbeitszeit, automatisch
from apps.personal.models import ArbeitszeitEinstellungen, Zeitbuchung

pytestmark = pytest.mark.django_db

TAFEL = "203.0.113.7"
ANDERS = "198.51.100.20"


@pytest.fixture
def fest(benutzer_mit_rolle):
    b = benutzer_mit_rolle("kim", rollen.AUSGABESTELLE)
    b.beschaeftigung = b.Beschaeftigung.FEST
    b.save()
    return b


def orte(*adressen, **werte):
    e = ArbeitszeitEinstellungen.laden()
    for i, a in enumerate((*adressen, "", "", "")[:3], start=1):
        setattr(e, f"arbeitsort_{i}", a)
    for k, v in werte.items():
        setattr(e, k, v)
    e.save()


def aufrufen(client, ip=ANDERS, **kopf):
    """Eine Seite aufrufen; die Drossel (einmal je Minute) vorher zurücksetzen."""
    sitzung = client.session
    sitzung.pop(automatisch.SITZUNG_NAECHSTER, None)
    sitzung.save()
    return client.get(reverse("personal:meine_arbeitszeit"), REMOTE_ADDR=ip, **kopf)


def test_kommen_automatisch_an_der_adresse(client, anmelden, fest):
    orte(TAFEL)
    anmelden(client, fest)
    antwort = aufrufen(client, TAFEL)
    b = Zeitbuchung.objects.get(benutzer=fest)
    assert b.automatisch and b.ende is None and b.zuletzt_aktiv == b.beginn
    assert "automatisch gestempelt" in antwort.content.decode()
    aufrufen(client, TAFEL)
    assert Zeitbuchung.objects.filter(benutzer=fest).count() == 1


def test_proxy_adresse_zaehlt(client, anmelden, fest):
    orte(TAFEL)
    anmelden(client, fest)
    aufrufen(client, "10.0.0.2", HTTP_X_REAL_IP=TAFEL)
    assert Zeitbuchung.objects.filter(benutzer=fest, automatisch=True).exists()


def test_andere_adresse_nicht(client, anmelden, fest):
    orte(TAFEL)
    anmelden(client, fest)
    aufrufen(client, ANDERS)
    assert not Zeitbuchung.objects.exists()


def test_ohne_adressen_nichts(client, anmelden, fest):
    anmelden(client, fest)
    aufrufen(client, TAFEL)
    assert not Zeitbuchung.objects.exists()


@pytest.mark.parametrize(
    ("ort", "ip"),
    [("198.51.100.0/24", "198.51.100.99"), ("2001:db8::/48", "2001:db8::5"), (TAFEL, TAFEL)],
)
def test_netze(ort, ip, rf):
    orte("kein netz", ort)
    anfrage = rf.get("/", REMOTE_ADDR=ip)
    assert automatisch.am_ort_adresse(anfrage)
    assert not automatisch.am_ort_adresse(rf.get("/", REMOTE_ADDR="192.0.2.1"))
    assert not automatisch.am_ort_adresse(rf.get("/", REMOTE_ADDR="unbekannt"))


def test_nur_wer_arbeitszeit_erfasst(client, anmelden, benutzer_mit_rolle):
    ehrenamt = benutzer_mit_rolle("eli", rollen.AUSGABESTELLE)
    assert not arbeitszeit.erfasst(ehrenamt)
    orte(TAFEL)
    anmelden(client, ehrenamt)
    aufrufen(client, TAFEL)
    assert not Zeitbuchung.objects.exists()


def test_hintergrund_abfragen_zaehlen_nicht(client, anmelden, fest):
    orte(TAFEL)
    anmelden(client, fest)
    aufrufen(client, TAFEL, HTTP_HX_REQUEST="true")
    aufrufen(client, TAFEL, HTTP_SEC_FETCH_MODE="cors")
    assert not Zeitbuchung.objects.exists()
    aufrufen(client, TAFEL, HTTP_SEC_FETCH_MODE="navigate")
    assert Zeitbuchung.objects.exists()


def test_nicht_nach_gehen_von_hand(client, anmelden, fest):
    orte(TAFEL)
    anmelden(client, fest)
    aufrufen(client, TAFEL)
    arbeitszeit.gehen(fest, timezone.now() + dt.timedelta(minutes=5))
    aufrufen(client, TAFEL)
    assert Zeitbuchung.objects.filter(benutzer=fest).count() == 1


def test_nicht_in_der_pause(client, anmelden, fest):
    orte(TAFEL)
    anmelden(client, fest)
    aufrufen(client, TAFEL)
    arbeitszeit.gehen(fest, timezone.now() + dt.timedelta(minutes=5), pause=True)
    aufrufen(client, TAFEL)
    assert Zeitbuchung.objects.filter(benutzer=fest).count() == 1


def test_ruhezeit_beendet_zur_letzten_aktivitaet(fest, benutzer_mit_rolle):
    orte(TAFEL, ruhe_minuten=30)
    fest.zeit_gehen = fest.ZeitGehen.RUHE
    fest.save()
    hand = benutzer_mit_rolle("hans", rollen.AUSGABESTELLE)
    hand.zeit_gehen = hand.ZeitGehen.HAND
    hand.save()
    jetzt = timezone.now().replace(microsecond=0)
    aktiv = jetzt - dt.timedelta(minutes=31)
    b = Zeitbuchung.objects.create(benutzer=fest, beginn=aktiv - dt.timedelta(hours=2),
                                   automatisch=True, zuletzt_aktiv=aktiv)  # fmt: skip
    h = Zeitbuchung.objects.create(benutzer=hand, beginn=aktiv - dt.timedelta(hours=2),
                                   automatisch=True, zuletzt_aktiv=aktiv)  # fmt: skip
    ohne = Zeitbuchung.objects.create(benutzer=fest, beginn=jetzt - dt.timedelta(days=2))
    assert automatisch.ruhe_beenden(jetzt) == 1
    b.refresh_from_db()
    h.refresh_from_db()
    ohne.refresh_from_db()
    assert b.ende == aktiv and b.ende_automatisch and not b.pause
    assert h.ende is None  # „Gehen“ von Hand
    assert ohne.ende is None  # nie am Arbeitsort gewesen


def test_ruhezeit_noch_nicht_um(fest):
    orte(TAFEL, ruhe_minuten=30)
    fest.zeit_gehen = fest.ZeitGehen.RUHE
    fest.save()
    jetzt = timezone.now()
    Zeitbuchung.objects.create(benutzer=fest, beginn=jetzt - dt.timedelta(hours=1),
                               zuletzt_aktiv=jetzt - dt.timedelta(minutes=29))  # fmt: skip
    assert automatisch.ruhe_beenden(jetzt) == 0


def test_ruhezeit_im_regelmaessigen_befehl(fest):
    fest.zeit_gehen = fest.ZeitGehen.RUHE
    fest.save()
    vorher = timezone.now() - dt.timedelta(hours=3)
    b = Zeitbuchung.objects.create(benutzer=fest, beginn=vorher, automatisch=True,
                                   zuletzt_aktiv=vorher)  # fmt: skip
    call_command("benachrichtigungen_senden")
    b.refresh_from_db()
    assert b.ende_automatisch and b.ende == vorher + dt.timedelta(minutes=1)


def test_nach_ruhezeit_wieder_kommen(client, anmelden, fest):
    """Nach dem automatischen Gehen (z. B. Mittagspause) kommt man automatisch wieder."""
    orte(TAFEL, ruhe_minuten=30)
    fest.zeit_gehen = fest.ZeitGehen.RUHE
    fest.save()
    vorher = timezone.now() - dt.timedelta(hours=1)
    Zeitbuchung.objects.create(benutzer=fest, beginn=vorher - dt.timedelta(hours=1),
                               automatisch=True, zuletzt_aktiv=vorher)  # fmt: skip
    anmelden(client, fest)
    aufrufen(client, TAFEL)
    erste, zweite = Zeitbuchung.objects.filter(benutzer=fest).order_by("beginn")
    assert erste.ende == vorher and erste.ende_automatisch
    assert zweite.automatisch and zweite.ende is None


def test_aktivitaet_auch_bei_kommen_von_hand(client, anmelden, fest):
    orte(TAFEL)
    anmelden(client, fest)
    b = arbeitszeit.kommen(fest, timezone.now() - dt.timedelta(minutes=10))
    aufrufen(client, TAFEL)
    b.refresh_from_db()
    assert not b.automatisch and b.zuletzt_aktiv > b.beginn


# --- Arbeitsgerät -----------------------------------------------------------------------


def test_geraet_merken_nur_mit_recht(client, anmelden, fest):
    anmelden(client, fest)
    assert (
        "Dieses Gerät als Arbeitsplatz"
        not in client.get(reverse("konten:mein_konto")).content.decode()
    )
    antwort = client.post(reverse("personal:arbeitsplatz"), {"aktion": "merken"})
    assert antwort.status_code == 403


def test_geraet_merken_und_vergessen(client, anmelden, fest, recht_geben):
    recht_geben(rollen.AUSGABESTELLE, automatisch.RECHT_GERAET)
    anmelden(client, fest)
    assert "Als Arbeitsplatz merken" in client.get(reverse("konten:mein_konto")).content.decode()
    client.post(reverse("personal:arbeitsplatz"), {"aktion": "merken"})
    assert automatisch.COOKIE in client.cookies
    assert "als Arbeitsplatz gemerkt" in client.get(reverse("konten:mein_konto")).content.decode()
    aufrufen(client, ANDERS)  # keine Adresse eingetragen – das Gerät genügt
    assert Zeitbuchung.objects.get(benutzer=fest).automatisch
    client.post(reverse("personal:arbeitsplatz"), {"aktion": "vergessen"})
    assert not client.cookies[automatisch.COOKIE].value


def test_alle_geraete_vergessen(client, anmelden, fest, recht_geben):
    recht_geben(rollen.AUSGABESTELLE, automatisch.RECHT_GERAET)
    anmelden(client, fest)
    client.post(reverse("personal:arbeitsplatz"), {"aktion": "merken"})
    alt = client.cookies[automatisch.COOKIE].value
    client.post(reverse("personal:arbeitsplatz"), {"aktion": "alle"})
    fest.refresh_from_db()
    assert fest.arbeitsplatz_stand == 1
    client.cookies[automatisch.COOKIE] = alt  # z. B. auf dem verlorenen Handy
    aufrufen(client, ANDERS)
    assert not Zeitbuchung.objects.exists()


def test_geraet_gilt_nur_fuer_das_eigene_konto(client, anmelden, fest, recht_geben,
                                                benutzer_mit_rolle):  # fmt: skip
    recht_geben(rollen.AUSGABESTELLE, automatisch.RECHT_GERAET)
    andere = benutzer_mit_rolle("ola", rollen.AUSGABESTELLE)
    andere.beschaeftigung = andere.Beschaeftigung.FEST
    andere.save()
    anmelden(client, fest)
    client.post(reverse("personal:arbeitsplatz"), {"aktion": "merken"})
    client.logout()
    anmelden(client, andere)
    aufrufen(client, ANDERS)
    assert not Zeitbuchung.objects.exists()


def test_geraet_ohne_recht_gilt_nicht_mehr(client, anmelden, fest, recht_geben):
    from apps.konten.models import Rolle

    recht_geben(rollen.AUSGABESTELLE, automatisch.RECHT_GERAET)
    anmelden(client, fest)
    client.post(reverse("personal:arbeitsplatz"), {"aktion": "merken"})
    rolle = Rolle.objects.get(gruppe__name=rollen.AUSGABESTELLE)
    rolle.rechte = [r for r in rolle.rechte if r != automatisch.RECHT_GERAET]
    rolle.save()
    aufrufen(client, ANDERS)
    assert not Zeitbuchung.objects.exists()


def test_gefaelschtes_cookie(client, anmelden, fest, recht_geben):
    recht_geben(rollen.AUSGABESTELLE, automatisch.RECHT_GERAET)
    anmelden(client, fest)
    client.cookies[automatisch.COOKIE] = "erfunden:abc"
    aufrufen(client, ANDERS)
    assert not Zeitbuchung.objects.exists()


# --- Einstellungen ------------------------------------------------------------------------


def test_adressen_nur_mit_recht(client, anmelden, benutzer_mit_rolle):
    leitung = benutzer_mit_rolle("pia", "Personalverwaltung")
    orte(TAFEL)
    anmelden(client, leitung)
    url = reverse("personal:arbeitszeit_einstellungen")
    seite = client.get(url).content.decode()
    assert TAFEL in seite and 'name="orte-arbeitsort_1"' not in seite
    antwort = client.post(url, {"teil": "orte", "orte-arbeitsort_1": ANDERS,
                                "orte-ruhe_minuten": "60"})  # fmt: skip
    assert antwort.status_code == 403
    assert ArbeitszeitEinstellungen.laden().arbeitsort_1 == TAFEL


def test_adressen_speichern(client, anmelden, admin):
    anmelden(client, admin)
    url = reverse("personal:arbeitszeit_einstellungen")
    seite = client.get(url, REMOTE_ADDR=TAFEL).content.decode()
    assert 'name="orte-arbeitsort_1"' in seite and f"<strong>{TAFEL}</strong>" in seite
    daten = {"teil": "orte", "orte-arbeitsort_1": f" {TAFEL} ",
             "orte-arbeitsort_2": "198.51.100.7/24", "orte-ruhe_minuten": "45"}  # fmt: skip
    client.post(url, daten)
    e = ArbeitszeitEinstellungen.laden()
    assert (e.arbeitsort_1, e.arbeitsort_2, e.ruhe_minuten) == (TAFEL, "198.51.100.0/24", 45)
    assert e.aktiv  # das andere Formular bleibt unberührt


def test_ungueltige_adresse(client, anmelden, admin):
    anmelden(client, admin)
    antwort = client.post(reverse("personal:arbeitszeit_einstellungen"),
                          {"teil": "orte", "orte-arbeitsort_1": "tafel.example",
                           "orte-ruhe_minuten": "60"})  # fmt: skip
    assert "Keine gültige Adresse" in antwort.content.decode()
    assert ArbeitszeitEinstellungen.laden().arbeitsort_1 == ""


def test_gehen_je_person(client, anmelden, admin, fest):
    anmelden(client, admin)
    seite = client.get(reverse("personal:person", args=[fest.pk])).content.decode()
    assert "Gehen“ automatisch, wenn eine Weile keine Eingabe kommt" in seite
    assert fest.zeit_gehen == "ruhe"  # Vorgabe (ADR 0239)
    client.post(reverse("personal:zeit_gehen", args=[fest.pk]), {"zeit_gehen": "hand"})
    fest.refresh_from_db()
    assert fest.zeit_gehen == "hand"
    client.post(reverse("personal:zeit_gehen", args=[fest.pk]), {"zeit_gehen": "unsinn"})
    fest.refresh_from_db()
    assert fest.zeit_gehen == "hand"


def test_kennzeichen_in_liste_und_auskunft(client, anmelden, fest, pdf_text):
    from apps.konten import auskunft

    jetzt = timezone.now().replace(microsecond=0)
    Zeitbuchung.objects.create(benutzer=fest, beginn=jetzt - dt.timedelta(hours=2),
                               ende=jetzt - dt.timedelta(hours=1), automatisch=True,
                               ende_automatisch=True)  # fmt: skip
    anmelden(client, fest)
    seite = client.get(reverse("personal:meine_arbeitszeit")).content.decode()
    assert "Gehen automatisch nach der Ruhezeit" in seite
    from django.http import HttpResponse

    pdf = HttpResponse(auskunft.mitarbeiter_pdf(fest), content_type="application/pdf")
    text = pdf_text(pdf)
    assert "(automatisch)" in text and "Gehen bei automatischem Kommen" in text
