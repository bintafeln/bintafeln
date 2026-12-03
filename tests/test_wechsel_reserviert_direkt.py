"""Wechselwunsch: Der Platz ist für den Kunden reserviert, er bestätigt aber nicht über den Link.
Die Verwaltung verlegt ihn dann selbst dorthin – die reservierte Kundengruppe steht dafür zur
Wahl, auch wenn sie durch seine eigene Reservierung voll ist. Alle Daten sind erfunden."""

import datetime as dt

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core import geheimnis
from apps.core.models import MailEinstellungen
from apps.kunden import gruppen, wechsel
from apps.kunden.models import Ausgabestelle, Haushalt, Kundengruppe, Person, Wechselwunsch

pytestmark = pytest.mark.django_db
LISTE = reverse("kunden:wechselwuensche")


@pytest.fixture
def lage(admin):
    m = MailEinstellungen.laden()
    m.server, m.port, m.benutzer, m.absender = "mail.example.org", 587, "tafel", "t@example.org"
    m.passwort_verschluesselt = geheimnis.verschluesseln("erfunden")
    m.save()
    zentrale = Ausgabestelle.objects.create(name="Zentrale")
    nord = Ausgabestelle.objects.create(name="Nord")
    alt = Kundengruppe.objects.create(name="Mi 12:00", ausgabestelle=zentrale, wochentage="Mi",
                                      uhrzeit=dt.time(12, 0), maximum=5)  # fmt: skip
    ziel = Kundengruppe.objects.create(name="Nord Mo", ausgabestelle=nord, wochentage="Mo",
                                       uhrzeit=dt.time(11, 0), maximum=1)  # fmt: skip
    h = Haushalt.objects.create(kundennummer="100", kundengruppe=alt, email="erika@example.org",
                                telefon="01234 5550")  # fmt: skip
    Person.objects.create(haushalt=h, ist_hauptperson=True, vorname="Erika", nachname="Muster")
    # der Wunsch nennt nur die Ausgabestelle, keine bestimmte Gruppe
    w = wechsel.eintragen(h, admin, "stelle", stelle=nord)
    return {"h": h, "w": w, "alt": alt, "ziel": ziel}


def _genehmigt(admin_client, lage, ab=None):
    daten = {"gruppe": lage["ziel"].pk, "antwort": ""}
    if ab:
        daten["ab"] = ab.isoformat()
    admin_client.post(reverse("kunden:wechsel_entscheiden", args=[lage["w"].pk]), daten)
    lage["w"].refresh_from_db()
    assert lage["w"].angebot_laeuft
    return lage["w"]


def test_reservierte_gruppe_steht_zur_wahl_und_ist_vorgewaehlt(admin_client, lage):
    spaeter = timezone.localdate() + dt.timedelta(days=10)
    w = _genehmigt(admin_client, lage, ab=spaeter)
    # der einzige Platz ist jetzt reserviert – für alle anderen ist die Gruppe voll
    assert gruppen.reservierte_zugaenge()[lage["ziel"].pk] == 1
    (eintrag,) = [z for z in wechsel.ziele(lage["h"], w) if z["gruppe"] == lage["ziel"]]
    assert eintrag["reserviert"] and not eintrag["voll"]
    assert wechsel.vorwahl(w) == (lage["ziel"].pk, spaeter)
    seite = admin_client.get(LISTE).content.decode()
    assert f'<option value="{lage["ziel"].pk}" selected>' in seite
    assert "(für diesen Kunden reserviert)" in seite
    assert f'value="{spaeter.isoformat()}"' in seite
    assert "selbst dorthin verlegen" in seite


def test_ohne_bestaetigung_in_die_reservierte_gruppe(admin_client, lage):
    w = _genehmigt(admin_client, lage)
    antwort = admin_client.post(
        reverse("kunden:wechsel_entscheiden", args=[w.pk]),
        {"gruppe": lage["ziel"].pk, "sofort": "1", "antwort": ""}, follow=True,
    ).content.decode()  # fmt: skip
    assert "genehmigt: Nord – Nord Mo" in antwort
    lage["h"].refresh_from_db()
    w.refresh_from_db()
    assert lage["h"].kundengruppe == lage["ziel"]
    assert w.status == Wechselwunsch.Status.GENEHMIGT
    assert lage["ziel"].pk not in gruppen.reservierte_zugaenge()  # die Reservierung ist erledigt


def test_frist_abgelaufen_bleibt_vorgewaehlt_fremde_reservierung_nicht(admin_client, admin, lage):
    w = _genehmigt(admin_client, lage)
    Wechselwunsch.objects.filter(pk=w.pk).update(
        angebot_bis=timezone.localdate() - dt.timedelta(days=1)
    )
    w.refresh_from_db()
    assert not w.angebot_laeuft
    # der Platz ist wieder frei und weiter vorgewählt – der Kunde hat nur nicht geantwortet
    (eintrag,) = [z for z in wechsel.ziele(lage["h"], w) if z["gruppe"] == lage["ziel"]]
    assert not eintrag["reserviert"] and not eintrag["voll"]
    assert wechsel.vorwahl(w)[0] == lage["ziel"].pk
    # hat der Kunde „Nein“ gesagt, ist nichts mehr vorgewählt (der Wunsch nannte keine Gruppe)
    Wechselwunsch.objects.filter(pk=w.pk).update(angebot_antwort="nein")
    w.refresh_from_db()
    assert wechsel.vorwahl(w) == (None, None)
    # hält ein anderer Kunde den Platz, steht die Gruppe für diesen nicht als reserviert da
    anderer = Haushalt.objects.create(kundennummer="200", kundengruppe=lage["alt"])
    Haushalt.objects.filter(pk=anderer.pk).update(kundengruppe=lage["ziel"])
    assert all(z["gruppe"] != lage["ziel"] or z["voll"] for z in wechsel.ziele(lage["h"], w))
