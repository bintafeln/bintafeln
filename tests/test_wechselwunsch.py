"""Wechselwunsch eines Kunden: andere Uhrzeit, anderer Tag, andere Ausgabestelle (ADR 0173).
Alle Daten sind erfunden."""

import datetime as dt

import pytest
from django.core import mail as django_mail
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.core import geheimnis
from apps.core.models import MailEinstellungen
from apps.kunden import an_stelle, wechsel
from apps.kunden.models import (
    Ausgabestelle,
    GeplanterWechsel,
    Haushalt,
    HaushaltEreignis,
    Kundengruppe,
    Nachricht,
    Notiz,
    Person,
    Wechselwunsch,
)

pytestmark = pytest.mark.django_db
LISTE = reverse("kunden:wechselwuensche")


def gruppe(name, stelle, tage, uhr, maximum=5):
    return Kundengruppe.objects.create(
        name=name, ausgabestelle=stelle, wochentage=tage, maximum=maximum,
        uhrzeit=dt.time(*uhr) if uhr else None,
    )  # fmt: skip


def haushalt(nummer, g, **mehr):
    h = Haushalt.objects.create(kundennummer=nummer, kundengruppe=g, **mehr)
    Person.objects.create(haushalt=h, ist_hauptperson=True, vorname="Erika",
                          nachname=f"Muster{nummer}")  # fmt: skip
    return h


@pytest.fixture
def lage(admin):
    m = MailEinstellungen.laden()
    m.server, m.port, m.benutzer, m.absender = "mail.example.org", 587, "tafel", "t@example.org"
    m.passwort_verschluesselt = geheimnis.verschluesseln("erfunden")
    m.save()
    zentrale = Ausgabestelle.objects.create(name="Zentrale")
    nord = Ausgabestelle.objects.create(name="Nord")
    g = {
        "mi12": gruppe("Mi 12:00", zentrale, "Mi", (12, 0)),
        "mi10": gruppe("Mi 10:00", zentrale, "Mi", (10, 0)),
        "mi14": gruppe("Mi 14:00", zentrale, "Mi", (14, 0), maximum=1),
        "do12": gruppe("Do 12:00", zentrale, "Do", (12, 0)),
        "nord": gruppe("Nord Mo", nord, "Mo", (11, 0)),
        "parken": gruppe("Parken", zentrale, "Mi", (9, 0)),
    }
    Kundengruppe.objects.filter(pk=g["parken"].pk).update(intern=True)
    haushalt("900", g["mi14"])  # macht „Mi 14:00“ voll
    h = haushalt("100", g["mi12"], telefon="01234 5550")
    return {"h": h, "st_zentrale": zentrale, "st_nord": nord, **g}


def namen(liste):
    return [e["gruppe"].name for e in liste]


def test_moeglichkeiten_grenzen_ein(lage):
    h = lage["h"]
    assert [a for a, _ in wechsel.arten(h)] == ["uhrzeit", "tag", "stelle"]
    # selber Tag: früher / später / egal – nur mit freiem Platz, nie die eigene oder eine interne
    assert namen(wechsel.moeglichkeiten(h, "uhrzeit", "frueher")) == ["Mi 10:00"]
    assert namen(wechsel.moeglichkeiten(h, "uhrzeit", "spaeter")) == []  # Mi 14:00 ist voll
    assert namen(wechsel.moeglichkeiten(h, "uhrzeit", "egal")) == ["Mi 10:00"]
    Kundengruppe.objects.filter(name="Mi 14:00").update(maximum=2)
    assert namen(wechsel.moeglichkeiten(h, "uhrzeit", "spaeter")) == ["Mi 14:00"]
    assert namen(wechsel.moeglichkeiten(h, "uhrzeit", "egal")) == ["Mi 10:00", "Mi 14:00"]
    # ein geplanter Zuzug belegt den Platz schon
    GeplanterWechsel.objects.create(
        haushalt=Haushalt.objects.get(kundennummer="900"), ziel_gruppe=lage["mi14"],
        ab=timezone.localdate() + dt.timedelta(days=3),
    )  # fmt: skip
    # anderer Tag an derselben Ausgabestelle, andere Ausgabestelle
    assert wechsel.tage_zur_wahl(h) == [("Do", "Donnerstag")]
    assert namen(wechsel.moeglichkeiten(h, "tag", tag="Do")) == ["Do 12:00"]
    assert wechsel.stellen_zur_wahl(h) == [lage["st_nord"]]
    assert namen(wechsel.moeglichkeiten(h, "stelle", stelle=lage["st_nord"].pk)) == ["Nord Mo"]
    assert wechsel.moeglichkeiten(h, "stelle") == [] and wechsel.moeglichkeiten(h, "x") == []
    assert wechsel.gruppe_text(lage["mi10"]) == "Zentrale – Mi 10:00 (Mi, 10:00 Uhr)"
    # ohne Kundengruppe bleibt nur die Wahl der Ausgabestelle
    ohne = haushalt("200", None)
    assert [a for a, _ in wechsel.arten(ohne)] == ["stelle"]
    assert wechsel.stellen_zur_wahl(ohne) == [lage["st_nord"], lage["st_zentrale"]]


def test_eintragen_schritt_fuer_schritt_mit_kontaktpruefung(admin_client, admin, lage):
    h = lage["h"]
    ziel = reverse("kunden:wechselwunsch", args=[h.kundennummer])
    # am Kunden steht der Knopf
    seite = admin_client.get(reverse("kunden:haushalt", args=[h.kundennummer])).content.decode()
    assert "will wechseln" in seite and ziel in seite
    # Schritt 1: nur die erste Frage
    seite = admin_client.get(ziel).content.decode()
    assert "1. Was soll sich ändern?" in seite and 'wechsel-frage" id="weiter' not in seite
    assert 'id="frei"' not in seite
    assert "Bisher: Zentrale – Mi 12:00" in seite
    # Schritt 2 erscheint mit der Wahl
    seite = admin_client.get(ziel, {"was": "uhrzeit"}).content.decode()
    assert "2. Früher oder später?" in seite and 'id="frei"' not in seite
    assert "2. An welchem Tag?" in admin_client.get(ziel, {"was": "tag"}).content.decode()
    # Schritt 3 und 4: freie Möglichkeiten und Erreichbarkeit (E-Mail fehlt, Telefon ist da)
    seite = admin_client.get(ziel, {"was": "uhrzeit", "richtung": "frueher"}).content.decode()
    assert "3. Was ist dafür aktuell frei?" in seite and "Mi 10:00" in seite
    assert "Mi 14:00" not in seite and "4. Ist der Kunde erreichbar?" in seite
    assert 'name="email"' in seite and 'name="telefon"' not in seite
    assert "Ohne E-Mail-Adresse können wir nicht zurückschreiben" in seite
    daten = {"was": "uhrzeit", "richtung": "frueher", "gruppe": lage["mi10"].pk}
    # ohne E-Mail und ohne Haken: Fehler, nichts gespeichert
    antwort = admin_client.post(ziel, daten)
    assert antwort.status_code == 200 and "E-Mail-Adresse des Kunden eintragen" in (
        antwort.content.decode()
    )
    assert not Wechselwunsch.objects.exists()
    assert "so nicht gültig" in admin_client.post(ziel, {**daten, "email": "x"}).content.decode()
    # ohne Wahl einer Möglichkeit: Fehler
    ohne = admin_client.post(ziel, {"was": "uhrzeit", "richtung": "frueher", "ohne_email": "1"})
    assert "eine der freien Möglichkeiten wählen" in ohne.content.decode()
    # mit E-Mail: gespeichert, E-Mail steht jetzt am Kunden, Notiz, Historie
    antwort = admin_client.post(
        ziel, {**daten, "email": "erika@example.org", "anmerkung": " wegen  Arbeit "}, follow=True
    )
    assert "Wir prüfen das; der Kunde wird per E-Mail benachrichtigt" in antwort.content.decode()
    w = Wechselwunsch.objects.get()
    assert (w.kundennummer, w.art, w.status, w.wunsch_gruppe) == (
        "100",
        "uhrzeit",
        "offen",
        lage["mi10"],
    )
    assert w.wunsch == "andere Uhrzeit am selben Tag (früher) → Zentrale – Mi 10:00 (Mi, 10:00 Uhr)"
    assert (w.anmerkung, w.ohne_email, w.von) == ("wegen Arbeit", False, "chefin")
    assert w.bisher.startswith("Zentrale – Mi 12:00")
    h.refresh_from_db()
    assert h.email == "erika@example.org" and h.geaendert_von == "chefin"
    assert HaushaltEreignis.objects.filter(kundennummer="100").exists()
    notiz = Notiz.objects.get(kundennummer="100")
    assert notiz.text.startswith("Will wechseln: andere Uhrzeit") and "prüft das" in notiz.text
    assert h.kundengruppe == lage["mi12"]  # entschieden ist noch nichts
    # ein zweiter Wunsch geht erst nach der Entscheidung
    seite = admin_client.get(ziel).content.decode()
    assert "schon ein Wechselwunsch offen" in seite and 'id="frei"' not in seite
    with pytest.raises(wechsel.WechselFehler, match="schon ein Wechselwunsch offen"):
        wechsel.eintragen(h, admin, "tag", tag="Do", gruppe=lage["do12"])


def test_ohne_email_nur_mit_haken_und_nichts_frei(admin_client, admin, lage):
    h = lage["h"]
    ziel = reverse("kunden:wechselwunsch", args=[h.kundennummer])
    # später ist nichts frei: der Wunsch wird trotzdem aufgenommen
    seite = admin_client.get(ziel, {"was": "uhrzeit", "richtung": "spaeter"}).content.decode()
    assert "nichts frei" in seite and 'type="radio"' not in seite
    antwort = admin_client.post(
        ziel, {"was": "uhrzeit", "richtung": "spaeter", "gruppe": "keine", "ohne_email": "1"},
        follow=True,
    )  # fmt: skip
    assert "Ohne E-Mail-Adresse können wir nicht zurückschreiben" in antwort.content.decode()
    w = Wechselwunsch.objects.get()
    assert w.wunsch_gruppe is None and w.ohne_email and "aktuell nichts frei" in w.wunsch
    # ganz ohne Kontakt geht es nicht; Telefon wird beim Kunden gespeichert
    stumm = haushalt("300", lage["mi12"])
    with pytest.raises(wechsel.WechselFehler, match="nicht erreichen"):
        wechsel.eintragen(stumm, admin, "tag", tag="Do", gruppe=lage["do12"], ohne_email=True)
    wechsel.eintragen(stumm, admin, "tag", tag="Do", gruppe=lage["do12"], ohne_email=True,
                      telefon=" 0123  456 ")  # fmt: skip
    stumm.refresh_from_db()
    assert stumm.telefon == "0123 456" and stumm.email == ""
    # eine Gruppe, die nicht zum Wunsch passt, wird abgelehnt
    dritter = haushalt("400", lage["mi12"], email="k@example.org")
    with pytest.raises(wechsel.WechselFehler, match="passt nicht"):
        wechsel.eintragen(dritter, admin, "tag", tag="Do", gruppe=lage["nord"])
    with pytest.raises(wechsel.WechselFehler, match="was sich ändern soll"):
        wechsel.eintragen(dritter, admin, "quatsch")


def test_genehmigen_sofort_spaeter_und_ablehnen(admin_client, admin, lage):
    h = lage["h"]
    Haushalt.objects.filter(pk=h.pk).update(email="erika@example.org")
    h.refresh_from_db()
    w = wechsel.eintragen(h, admin, "uhrzeit", "frueher", gruppe=lage["mi10"])
    seite = admin_client.get(LISTE).content.decode()
    assert "Offen (1)" in seite and "Mi 10:00" in seite and "Muster100" in seite
    assert admin_client.get(reverse("core:start")).content.decode().count("Wechselwünsche offen: 1")
    ziel = reverse("kunden:wechsel_entscheiden", args=[w.pk])
    # ohne Gruppe: Fehler; in der Vergangenheit: Fehler
    assert "neue Kundengruppe wählen" in admin_client.post(ziel, {}, follow=True).content.decode()
    gestern = (timezone.localdate() - dt.timedelta(days=1)).isoformat()
    vergangen = admin_client.post(ziel, {"gruppe": lage["mi10"].pk, "ab": gestern}, follow=True)
    assert "nicht in der Vergangenheit" in vergangen.content.decode()
    # „Ohne Bestätigung genehmigen“: Gruppe gleich gewechselt, Mail an den Kunden, Notizen
    antwort = admin_client.post(
        ziel,
        {"sofort": "1", "gruppe": lage["mi10"].pk, "antwort": "Bitte pünktlich sein."},
        follow=True,
    )
    assert "genehmigt" in antwort.content.decode() and "gesendet am" in antwort.content.decode()
    assert "steht bei den gemeldeten Ausweisen." in antwort.content.decode()
    h.refresh_from_db()
    w.refresh_from_db()
    assert h.kundengruppe == lage["mi10"] and w.status == "genehmigt"
    assert w.ab == timezone.localdate() and w.entschieden_von == "chefin"
    (post,) = django_mail.outbox
    assert post.to == ["erika@example.org"] and "genehmigt" in post.subject
    assert "Mi 10:00" in post.body and "Bitte pünktlich sein." in post.body
    texte = list(Notiz.objects.filter(kundennummer="100").values_list("text", flat=True))
    assert any(t.startswith("Wechselwunsch genehmigt: ab sofort") for t in texte)
    assert any(t.startswith("Ausweis drucken") for t in texte)
    # der neue Ausweis steht von selbst bei den gemeldeten Ausweisen (ADR 0182)
    meldung = Nachricht.objects.get(kundennummer="100", anliegen="ausweis")
    assert meldung.erledigt_am is None and meldung.text == "Wechsel zu Mi 10:00"
    assert meldung.stelle == lage["st_zentrale"]
    assert list(an_stelle.gemeldete(admin)[0]) == [h]
    assert "Zuletzt entschieden" in admin_client.get(LISTE).content.decode()
    # zweimal entscheiden geht nicht
    assert (
        "schon entschieden"
        in admin_client.post(ziel, {"gruppe": lage["mi10"].pk}, follow=True).content.decode()
    )
    # zu einem späteren Tag: als geplanter Wechsel, die Gruppe bleibt bis dahin
    w2 = wechsel.eintragen(h, admin, "tag", tag="Do", gruppe=lage["do12"])
    spaeter = timezone.localdate() + dt.timedelta(days=10)
    wechsel.genehmigen(w2, admin, lage["do12"], spaeter)
    h.refresh_from_db()
    plan = GeplanterWechsel.objects.get(haushalt=h, erledigt_am__isnull=True)
    assert h.kundengruppe == lage["mi10"] and (plan.ziel_gruppe, plan.ab) == (lage["do12"], spaeter)
    assert f"Ab dem {spaeter:%d.%m.%Y} gilt für Sie" in django_mail.outbox[-1].body
    # der Ausweis wird erst am Stichtag gemeldet – vorher zeigte er noch die alte Gruppe
    from apps.kunden import verlegung

    Nachricht.objects.all().delete()
    assert plan.ausweis_melden and verlegung.anwenden(spaeter - dt.timedelta(days=1)) == 0
    assert not Nachricht.objects.exists()
    assert verlegung.anwenden(spaeter) == 1
    assert Nachricht.objects.get().text == "Wechsel zu Do 12:00"
    assert verlegung.anwenden(spaeter) == 0 and Nachricht.objects.count() == 1
    Haushalt.objects.filter(pk=h.pk).update(kundengruppe=lage["mi10"])  # wie vor dem Stichtag
    # ablehnen: nichts ändert sich, Mail und Notiz
    w3 = wechsel.eintragen(h, admin, "stelle", stelle=lage["st_nord"], gruppe=lage["nord"])
    admin_client.post(reverse("kunden:wechsel_entscheiden", args=[w3.pk]),
                      {"ablehnen": "1", "antwort": "Dort ist es zu voll."})  # fmt: skip
    w3.refresh_from_db()
    h.refresh_from_db()
    assert w3.status == "abgelehnt" and h.kundengruppe == lage["mi10"]
    assert "leider nicht" in django_mail.outbox[-1].body
    assert "Dort ist es zu voll." in django_mail.outbox[-1].body
    assert Notiz.objects.filter(text__startswith="Wechselwunsch abgelehnt").exists()


def test_genehmigen_wartet_auf_die_bestaetigung_des_kunden(admin_client, admin, lage):
    """„Genehmigen“ (ADR 0182): Der Kunde bekommt die Mail mit dem Link und zieht erst um, wenn er
    dort bestätigt. Danach steht sein neuer Ausweis bei den gemeldeten."""
    import re

    from apps.kunden import gruppen

    h = lage["h"]
    Haushalt.objects.filter(pk=h.pk).update(email="erika@example.org")
    h.refresh_from_db()
    w = wechsel.eintragen(h, admin, "uhrzeit", "frueher", gruppe=lage["mi10"])
    ziel = reverse("kunden:wechsel_entscheiden", args=[w.pk])
    antwort = admin_client.post(
        ziel, {"gruppe": lage["mi10"].pk, "antwort": "Bitte pünktlich sein."}, follow=True
    ).content.decode()
    assert "Genehmigt (Zentrale – Mi 10:00" in antwort and "erst dann zieht er um" in antwort
    h.refresh_from_db()
    w.refresh_from_db()
    # noch nichts geändert: der Wunsch bleibt offen, der Platz ist reserviert
    assert h.kundengruppe == lage["mi12"] and w.status == "offen"
    assert w.angebot_laeuft and w.angebot_genehmigt
    assert gruppen.reservierte_zugaenge()[lage["mi10"].pk] == 1
    assert not Nachricht.objects.exists()
    (post,) = django_mail.outbox
    assert post.to == ["erika@example.org"]
    assert post.subject.startswith("Ihr Wechselwunsch ist genehmigt – bitte bestätigen")
    assert "Ihr Wunsch zu wechseln ist genehmigt: Zentrale – Mi 10:00" in post.body
    assert "Bitte pünktlich sein." in post.body and "Erst mit Ihrer Bestätigung" in post.body
    assert "Wir können Ihnen einen Platz anbieten" not in post.body
    schluessel = re.search(r"/kunden/wechsel/([\w-]+)/\?antwort=ja", post.body).group(1)
    assert Notiz.objects.filter(
        kundennummer="100", text__startswith="Wechselwunsch genehmigt: Zentrale – Mi 10:00"
    ).exists()
    # in der Liste: wartet auf Bestätigung, nur „Ohne Bestätigung genehmigen“ steht noch da
    liste = admin_client.get(LISTE).content.decode()
    assert "wartet auf Bestätigung" in liste and "Ohne Bestätigung genehmigen" in liste
    assert 'name="genehmigen"' not in liste
    kundenseite = admin_client.get(reverse("kunden:haushalt", args=["100"])).content.decode()
    assert "Genehmigter Wechsel" in kundenseite and "genehmigt am" in kundenseite
    # zweimal genehmigen schickt keine zweite Mail
    doppelt = admin_client.post(ziel, {"gruppe": lage["mi10"].pk}, follow=True).content.decode()
    assert "läuft schon ein Angebot" in doppelt and len(django_mail.outbox) == 1
    # der Kunde: Aufruf ändert nichts, erst der Knopf
    seite = reverse("kunden:wechsel_angebot", args=[schluessel])
    kunde = Client()
    offen = kunde.get(seite).content.decode()
    assert "Ihr Wunsch zu wechseln ist genehmigt" in offen and "Muster100" not in offen
    h.refresh_from_db()
    assert h.kundengruppe == lage["mi12"]
    kunde.post(seite, {"antwort": "ja"})
    h.refresh_from_db()
    w.refresh_from_db()
    assert h.kundengruppe == lage["mi10"] and w.status == "genehmigt"
    assert w.entschieden_von == "automatisch (vom Kunden bestätigt)"  # nicht, wer anbot
    assert "der Wechsel ist eingetragen" in kunde.get(seite).content.decode()
    # … und sein neuer Ausweis ist gemeldet; der Link taugt nur einmal
    assert Nachricht.objects.get(kundennummer="100", anliegen="ausweis").erledigt_am is None
    kunde.post(seite, {"antwort": "nein"})
    w.refresh_from_db()
    assert w.status == "genehmigt" and w.angebot_antwort == "ja"


def test_genehmigen_ohne_email_gilt_sofort_und_voll_geht(admin_client, admin, lage):
    """Ohne E-Mail-Adresse kann niemand bestätigen: Der Wechsel gilt wie bisher gleich. Und die
    Verwaltung darf auch in eine volle Gruppe genehmigen (mit Bestätigung des Kunden)."""
    h = lage["h"]
    w = wechsel.eintragen(h, admin, "uhrzeit", "frueher", gruppe=lage["mi10"], ohne_email=True)
    liste = admin_client.get(LISTE).content.decode()
    assert "Genehmigen (gilt sofort)" in liste
    admin_client.post(reverse("kunden:wechsel_entscheiden", args=[w.pk]),
                      {"gruppe": lage["mi10"].pk})  # fmt: skip
    h.refresh_from_db()
    w.refresh_from_db()
    assert h.kundengruppe == lage["mi10"] and w.status == "genehmigt" and not django_mail.outbox
    assert Nachricht.objects.filter(kundennummer="100", anliegen="ausweis").count() == 1
    # volle Gruppe „Mi 14:00“: anbieten geht nicht, genehmigen schon
    Haushalt.objects.filter(pk=h.pk).update(email="erika@example.org")
    h.refresh_from_db()
    w2 = wechsel.eintragen(h, admin, "uhrzeit", "spaeter")  # ohne Gruppe: dort ist nichts frei
    with pytest.raises(wechsel.WechselFehler, match="ist voll"):
        wechsel.anbieten(w2, admin, lage["mi14"], None, "", lambda s: f"https://x.example/{s}/")
    w2 = wechsel.genehmigen_und_fragen(w2, admin, lage["mi14"], None, "",
                                       lambda s: f"https://x.example/{s}/")  # fmt: skip
    assert w2.status == "offen" and w2.angebot_laeuft and w2.angebot_genehmigt
    # dieselbe Meldung wird nicht doppelt angelegt
    assert an_stelle.ausweis_melden(h, "chefin", "noch einmal") is False


def test_ohne_email_keine_mail_und_frist(admin, lage):
    h = lage["h"]
    w = wechsel.eintragen(h, admin, "uhrzeit", "frueher", gruppe=lage["mi10"], ohne_email=True)
    wechsel.genehmigen(w, admin, lage["mi10"])
    w.refresh_from_db()
    assert not django_mail.outbox and w.mail_stand.startswith("keine E-Mail-Adresse")
    # entschiedene verschwinden nach 90 Tagen, offene bleiben
    from apps.kunden.models import alte_wechselwuensche_loeschen

    offen = wechsel.eintragen(h, admin, "tag", tag="Do", gruppe=lage["do12"], ohne_email=True)
    Wechselwunsch.objects.filter(pk=w.pk).update(
        entschieden_am=timezone.now() - dt.timedelta(days=91)
    )
    assert alte_wechselwuensche_loeschen() == 1
    assert list(Wechselwunsch.objects.all()) == [offen]


def test_rechte(lage, admin, benutzer_mit_rolle, anmelden, recht_geben, pdf_text, admin_client):
    h = lage["h"]
    w = wechsel.eintragen(h, admin, "uhrzeit", "frueher", gruppe=lage["mi10"], ohne_email=True)
    buero = anmelden(Client(), benutzer_mit_rolle("bernd", "Büro"))
    # eintragen darf, wer Notizen schreibt; entscheiden nur mit dem eigenen Recht
    assert buero.get(reverse("kunden:wechselwunsch", args=["100"])).status_code == 200
    assert buero.get(LISTE).status_code == 403
    ziel = reverse("kunden:wechsel_entscheiden", args=[w.pk])
    assert buero.post(ziel, {"gruppe": lage["mi10"].pk}).status_code == 403
    assert "Wechselwünsche" not in buero.get(reverse("core:start")).content.decode()
    recht_geben("Büro", "kunden.wechsel_entscheiden")
    buero = anmelden(Client(), benutzer_mit_rolle("berta", "Büro"))
    assert buero.get(LISTE).status_code == 200
    assert "Wechselwünsche" in buero.get(reverse("core:start")).content.decode()
    # steht in der Auskunft zum Kunden
    auskunft = pdf_text(admin_client.get(reverse("kunden:auskunft", args=["100"])))
    assert "Wechselwünsche" in auskunft and "andere Uhrzeit" in auskunft


def test_am_einlass_ueber_die_notizen(admin_client, lage):
    """Der Knopf steht am Einlass bei den Notizen, und nach dem Eintragen ist man wieder am
    Einlass bei diesem Kunden."""
    einlass = reverse("ausgabe:empfang")
    weg = reverse("kunden:wechselwunsch", args=["100"])
    seite = admin_client.get(einlass, {"nummer": "100"}, HTTP_HX_REQUEST="true").content.decode()
    assert f'href="{weg}?von=einlass"' in seite and "will wechseln" in seite

    seite = admin_client.get(weg, {"von": "einlass", "was": "uhrzeit", "richtung": "frueher"})
    assert f'href="{einlass}?nummer=100"' in seite.content.decode()  # „zurück zum Kunden“
    antwort = admin_client.post(weg, {
        "von": "einlass", "was": "uhrzeit", "richtung": "frueher",
        "gruppe": str(lage["mi10"].pk), "email": "erika@example.org",
    })  # fmt: skip
    assert antwort.status_code == 302 and antwort["Location"] == f"{einlass}?nummer=100"
    assert Wechselwunsch.objects.get(kundennummer="100").wunsch_gruppe == lage["mi10"]
    # Zurück am Einlass steht der Wunsch als Notiz beim Kunden
    seite = admin_client.get(einlass, {"nummer": "100"}, HTTP_HX_REQUEST="true").content.decode()
    assert "Will wechseln:" in seite


def _angebot(admin_client, admin, lage, **mehr):
    """Legt einen Wunsch an, bietet den Platz „Mi 14:00“ (Maximum 1) an und liefert Wunsch und
    Schlüssel aus dem Link der Mail."""
    import re

    h = lage["h"]
    Haushalt.objects.filter(pk=h.pk).update(email="erika@example.org")
    h.refresh_from_db()
    Kundengruppe.objects.filter(pk=lage["mi14"].pk).update(maximum=2)  # genau ein Platz frei
    w = wechsel.eintragen(h, admin, "uhrzeit", "spaeter", gruppe=lage["mi14"])
    antwort = admin_client.post(
        reverse("kunden:wechsel_entscheiden", args=[w.pk]),
        {
            "anbieten": "1",
            "senden": "1",
            "gruppe": lage["mi14"].pk,
            "antwort": "Bitte Tasche mitbringen.",
            **mehr,
        },
        follow=True,
    )
    assert "Platz angeboten" in antwort.content.decode()
    (post,) = django_mail.outbox
    schluessel = re.search(r"/kunden/wechsel/([\w-]+)/\?antwort=ja", post.body).group(1)
    w.refresh_from_db()
    return w, schluessel, post


def test_platz_anbieten_und_kunde_bestaetigt(admin_client, admin, lage):
    """Angebot per Mail mit Link: Der Platz ist reserviert, ein bloßer Aufruf ändert nichts,
    erst der Knopf bestätigt – dann zieht der Kunde von selbst um (ADR 0175)."""
    from apps.kunden import gruppen

    w, schluessel, post = _angebot(admin_client, admin, lage)
    assert post.to == ["erika@example.org"] and "Platz anbieten" in post.subject
    assert "Mi 14:00" in post.body and "Bitte Tasche mitbringen." in post.body
    html = post.alternatives[0][0]
    assert (
        "Ja, ich möchte wechseln" in html and f"/kunden/wechsel/{schluessel}/?antwort=nein" in html
    )
    # gespeichert ist nur die Prüfsumme; im Mail-Archiv steht der Link nicht
    from apps.core.models import GesendeteMail

    assert schluessel not in w.angebot_schluessel and len(w.angebot_schluessel) == 64
    assert not GesendeteMail.objects.filter(text__contains=schluessel).exists()
    assert w.status == "offen" and w.angebot_laeuft
    assert w.angebot_bis == timezone.localdate() + dt.timedelta(days=wechsel.ANGEBOT_TAGE)
    # reserviert: Die Gruppe mit einem Platz ist für andere nicht mehr frei
    assert gruppen.reservierte_zugaenge()[lage["mi14"].pk] == 1
    anderer = haushalt("200", lage["mi12"])
    assert "Mi 14:00" not in namen(wechsel.moeglichkeiten(anderer, "uhrzeit", "spaeter"))
    liste = admin_client.get(LISTE).content.decode()
    assert "Antwort bis" in liste and 'name="anbieten"' not in liste  # läuft: kein zweites
    # ein zweites Angebot geht nicht, solange eines läuft
    with pytest.raises(wechsel.WechselFehler):
        wechsel.anbieten(w, admin, lage["mi10"], None, "", lambda s: s)

    # Die Seite ist ohne Anmeldung erreichbar und zeigt nur das Angebot, keinen Namen
    kunde = Client()
    seite = reverse("kunden:wechsel_angebot", args=[schluessel])
    inhalt = kunde.get(seite + "?antwort=ja").content.decode()
    assert "Mi 14:00" in inhalt and "Ja, verbindlich wechseln" in inhalt
    assert "Muster100" not in inhalt and "Erika" not in inhalt and ">100<" not in inhalt
    lage["h"].refresh_from_db()
    assert lage["h"].kundengruppe == lage["mi12"]  # der bloße Aufruf hat nichts geändert
    assert kunde.get(reverse("kunden:wechsel_angebot", args=["falsch"])).status_code == 404

    django_mail.outbox.clear()
    antwort = kunde.post(seite, {"antwort": "ja"}, follow=True).content.decode()
    assert "der Wechsel ist eingetragen" in antwort
    lage["h"].refresh_from_db()
    w.refresh_from_db()
    assert lage["h"].kundengruppe == lage["mi14"]
    assert w.status == "genehmigt" and w.angebot_antwort == "ja"
    assert w.entschieden_von == "automatisch (vom Kunden bestätigt)"
    assert "genehmigt" in django_mail.outbox[0].subject  # Bestätigung an den Kunden
    # ein zweiter Klick ändert nichts mehr
    assert "der Wechsel ist eingetragen" in kunde.post(seite, {"antwort": "nein"},
                                                       follow=True).content.decode()  # fmt: skip
    w.refresh_from_db()
    assert w.angebot_antwort == "ja"
    assert gruppen.reservierte_zugaenge().get(lage["mi14"].pk, 0) == 0


def test_angebot_spaeter_abgelehnt_abgelaufen(admin_client, admin, lage):
    kunde = Client()
    spaeter = timezone.localdate() + dt.timedelta(days=20)
    w, schluessel, _ = _angebot(admin_client, admin, lage, ab=spaeter.isoformat())
    seite = reverse("kunden:wechsel_angebot", args=[schluessel])
    # „Nein“: nichts ändert sich, der Wunsch bleibt offen, die Verwaltung sieht die Antwort
    assert "Sie möchten nicht wechseln" in kunde.post(seite, {"antwort": "nein"},
                                                     follow=True).content.decode()  # fmt: skip
    w.refresh_from_db()
    lage["h"].refresh_from_db()
    assert w.status == "offen" and w.angebot_antwort == "nein" and not w.angebot_laeuft
    assert lage["h"].kundengruppe == lage["mi12"]
    liste = admin_client.get(LISTE).content.decode()
    assert "vom Kunden abgelehnt" in liste and 'name="anbieten"' in liste  # neu anbieten geht
    assert Notiz.objects.filter(kundennummer="100", text__startswith="Angebotenen Platz").exists()
    # neues Angebot mit späterem Datum: „Ja“ plant den Wechsel zum Stichtag
    django_mail.outbox.clear()
    import re

    ziel = reverse("kunden:wechsel_entscheiden", args=[w.pk])
    admin_client.post(ziel, {"anbieten": "1", "senden": "1", "gruppe": lage["mi14"].pk,
                             "ab": spaeter.isoformat()})  # fmt: skip
    neu = re.search(r"/kunden/wechsel/([\w-]+)/", django_mail.outbox[0].body).group(1)
    assert neu != schluessel
    assert kunde.get(seite).status_code == 404  # der alte Link gilt nicht mehr
    seite = reverse("kunden:wechsel_angebot", args=[neu])
    # abgelaufen: die Seite sagt es, nichts passiert, der Platz ist wieder frei
    Wechselwunsch.objects.filter(pk=w.pk).update(
        angebot_bis=timezone.localdate() - dt.timedelta(days=1))  # fmt: skip
    assert "gilt nicht mehr" in kunde.post(seite, {"antwort": "ja"},
                                          follow=True).content.decode()  # fmt: skip
    assert "keine Antwort" in admin_client.get(LISTE).content.decode()
    from apps.kunden import gruppen

    assert gruppen.reservierte_zugaenge().get(lage["mi14"].pk, 0) == 0
    Wechselwunsch.objects.filter(pk=w.pk).update(angebot_bis=timezone.localdate())
    kunde.post(seite, {"antwort": "ja"})
    w.refresh_from_db()
    lage["h"].refresh_from_db()
    assert w.status == "genehmigt" and w.ab == spaeter
    assert lage["h"].kundengruppe == lage["mi12"]  # erst zum Stichtag
    assert GeplanterWechsel.objects.get(haushalt=lage["h"]).ab == spaeter


def test_angebot_ohne_email_geht_nicht(admin_client, admin, lage):
    w = wechsel.eintragen(lage["h"], admin, "uhrzeit", "frueher", gruppe=lage["mi10"],
                          ohne_email=True)  # fmt: skip
    liste = admin_client.get(LISTE).content.decode()
    assert "Ohne E-Mail-Adresse geht kein Angebot" in liste
    ziel = reverse("kunden:wechsel_entscheiden", args=[w.pk])
    antwort = admin_client.post(
        ziel, {"anbieten": "1", "senden": "1", "gruppe": lage["mi10"].pk}, follow=True
    )
    assert "keine E-Mail-Adresse" in antwort.content.decode()
    w.refresh_from_db()
    assert not w.angebot_am and not django_mail.outbox


def test_angebot_nennt_anschrift_und_weg(admin_client, admin, lage):
    """Die Mail sagt, wo die Ausgabestelle ist, und verlinkt den Weg von der Wohnung des Kunden
    dorthin; ohne dessen Anschrift nur die Ausgabestelle auf der Karte, ohne Anschrift der
    Ausgabestelle nichts davon."""
    from urllib.parse import quote_plus

    h, stelle, g = lage["h"], lage["st_zentrale"], lage["mi14"]
    tag = timezone.localdate() + dt.timedelta(days=7)
    # ohne Anschrift der Ausgabestelle: kein Abschnitt
    assert wechsel.ort_der_gruppe(g, h) == {}
    assert "Adresse der Ausgabestelle" not in wechsel.angebot_vorschau(h, g, tag, "")["text"]
    Ausgabestelle.objects.filter(pk=stelle.pk).update(strasse="Musterweg 1", plz="12345",
                                                      ort="Musterstadt")  # fmt: skip
    g.refresh_from_db()
    # Kunde ohne Anschrift: die Ausgabestelle auf der Karte
    Haushalt.objects.filter(pk=h.pk).update(strasse="", plz="", ort="")
    h.refresh_from_db()
    ort = wechsel.ort_der_gruppe(g, h)
    assert ort["anschrift"] == "Musterweg 1, 12345 Musterstadt" and ort["name"] == "Zentrale"
    assert "/maps/search/" in ort["karte"] and "origin" not in ort["karte"]
    # mit Anschrift: der Weg von dort zur Ausgabestelle – in Text und HTML der Mail
    Haushalt.objects.filter(pk=h.pk).update(strasse="Lindenweg 2", plz="12345", ort="Musterstadt")
    h.refresh_from_db()
    post = wechsel.angebot_vorschau(h, g, tag, "")
    karte = wechsel.ort_der_gruppe(g, h)["karte"]
    assert (
        "/maps/dir/" in karte and "origin=" + quote_plus("Lindenweg 2, 12345 Musterstadt") in karte
    )
    assert "destination=" + quote_plus("Musterweg 1, 12345 Musterstadt") in karte
    assert "Adresse der Ausgabestelle:\nZentrale\nMusterweg 1, 12345 Musterstadt" in post["text"]
    assert karte in post["text"] and "Weg dorthin in Google Maps ansehen" in post["html"]
    assert karte.replace("&", "&amp;") in post["html"]


def test_angebot_texte_in_allen_sprachen():
    """Jede Sprache des Antrags hat alle Texte des Angebots, mit denselben Platzhaltern."""
    import re

    from apps.antraege import sprachen

    deutsch = wechsel.texte("de")
    for code in sprachen.NACH_CODE:
        assert (wechsel.TEXTE / f"{code}.json").is_file(), code
        t = wechsel.texte(code)
        assert set(t) == set(deutsch), code
        for schluessel, wert in deutsch.items():
            assert t[schluessel].strip(), (code, schluessel)
            assert re.findall(r"\{\w+\}", t[schluessel]) == re.findall(r"\{\w+\}", wert), (
                code, schluessel)  # fmt: skip


def test_angebot_deutsch_und_sprache_des_kunden(admin_client, admin, lage):
    """Mail und Seite: zuerst Deutsch, darunter die Sprache zur Staatsangehörigkeit der
    Hauptperson. Ohne Angabe (oder deutsch) bleibt es bei Deutsch."""
    from apps.antraege import sprachen
    from apps.core.auswahl import LAENDERCODE

    land = next(name for name, code in LAENDERCODE.items()
                if sprachen.LAND_SPRACHE.get(code) == "ar")  # fmt: skip
    Person.objects.filter(haushalt=lage["h"]).update(staatsangehoerigkeit=land)
    w, schluessel, post = _angebot(admin_client, admin, lage)
    ar = wechsel.texte("ar")
    deutsch_zuerst = post.body.index("Wir können Ihnen einen Platz anbieten")
    assert deutsch_zuerst < post.body.index(ar["angebot"])
    assert post.body.count("?antwort=ja") == 2 and ar["ja"] in post.body
    assert post.body.count("Bitte Tasche mitbringen.") == 1  # der freie Zusatz nur einmal
    html = post.alternatives[0][0]
    assert '<div lang="ar" dir="rtl">' in html and ar["nein"] in html
    seite = Client().get(reverse("kunden:wechsel_angebot", args=[schluessel])).content.decode()
    assert seite.index("Ja, verbindlich wechseln") < seite.index(ar["ja"])
    assert 'lang="ar" dir="rtl"' in seite and "{bis}" not in seite and "{ab}" not in seite
    # ohne Staatsangehörigkeit: nur Deutsch
    assert wechsel.zweitsprache(haushalt("300", lage["mi12"])) is None


def test_antworten_deutsch_und_sprache_des_kunden(admin, lage):
    """Genehmigt oder abgelehnt: zuerst Deutsch, darunter die Sprache des Kunden; die freie Antwort
    der Verwaltung nur im deutschen Teil. Auf der Angebotsseite auch der Hinweis zum Klick."""
    from apps.antraege import sprachen
    from apps.core.auswahl import LAENDERCODE

    land = next(name for name, code in LAENDERCODE.items()
                if sprachen.LAND_SPRACHE.get(code) == "ar")  # fmt: skip
    h = lage["h"]
    Person.objects.filter(haushalt=h).update(staatsangehoerigkeit=land)
    Haushalt.objects.filter(pk=h.pk).update(email="erika@example.org")
    h.refresh_from_db()
    ar = wechsel.texte("ar")
    w = wechsel.eintragen(h, admin, "uhrzeit", "frueher", gruppe=lage["mi10"])
    wechsel.genehmigen(w, admin, lage["mi10"], antwort="Bitte pünktlich sein.")
    post = django_mail.outbox[-1]
    ziel = wechsel.gruppe_text(lage["mi10"])
    assert post.body.index(f"Ab sofort gilt für Sie: {ziel}.") < post.body.index(ar["genehmigt"])
    assert ar["gilt_sofort"].format(ziel=ziel) in post.body and ar["ausweis"] in post.body
    assert post.body.count("Bitte pünktlich sein.") == 1
    html = post.alternatives[0][0]
    assert '<div lang="ar" dir="rtl">' in html and ar["ausweis"] in html
    w2 = wechsel.eintragen(h, admin, "stelle", stelle=lage["st_nord"], gruppe=lage["nord"])
    wechsel.ablehnen(w2, admin, antwort="Dort ist es zu voll.")
    post = django_mail.outbox[-1]
    assert post.body.index("leider nicht") < post.body.index(ar["abgelehnt"])
    assert post.body.count("Dort ist es zu voll.") == 1
    # ohne Staatsangehörigkeit: nur Deutsch
    Person.objects.filter(haushalt=h).update(staatsangehoerigkeit="")
    w3 = wechsel.eintragen(h, admin, "stelle", stelle=lage["st_nord"], gruppe=lage["nord"])
    wechsel.ablehnen(w3, admin)
    assert ar["abgelehnt"] not in django_mail.outbox[-1].body


def test_angebotsseite_hinweis_zweisprachig(admin_client, admin, lage):
    from apps.antraege import sprachen
    from apps.core.auswahl import LAENDERCODE

    land = next(name for name, code in LAENDERCODE.items()
                if sprachen.LAND_SPRACHE.get(code) == "ar")  # fmt: skip
    Person.objects.filter(haushalt=lage["h"]).update(staatsangehoerigkeit=land)
    w, schluessel, post = _angebot(admin_client, admin, lage)
    seite = Client().get(reverse("kunden:wechsel_angebot", args=[schluessel])).content.decode()
    assert "Erst mit Ihrem Klick" in seite and wechsel.texte("ar")["klick"] in seite


def test_vorschau_vor_dem_senden(admin_client, admin, lage):
    """„Platz anbieten“ zeigt erst die Mail; gesendet wird erst mit „Jetzt senden“."""
    Haushalt.objects.filter(pk=lage["h"].pk).update(email="erika@example.org")
    lage["h"].refresh_from_db()
    w = wechsel.eintragen(lage["h"], admin, "uhrzeit", "frueher", gruppe=lage["mi10"])
    ziel = reverse("kunden:wechsel_entscheiden", args=[w.pk])
    angaben = {"anbieten": "1", "gruppe": lage["mi10"].pk, "antwort": "Bitte Tasche mitbringen."}
    seite = admin_client.post(ziel, angaben).content.decode()
    assert "So bekommt der Kunde die E-Mail" in seite and "erika@example.org" in seite
    assert "Wir können Ihnen einen Platz anbieten" in seite and "Mi 10:00" in seite
    assert "Bitte Tasche mitbringen." in seite and "Jetzt senden" in seite
    assert 'name="senden"' in seite
    w.refresh_from_db()
    assert not django_mail.outbox and not w.angebot_am  # noch nichts gesendet
    # eine volle Gruppe lässt sich nicht anbieten
    voll = admin_client.post(ziel, {**angaben, "gruppe": lage["mi14"].pk}, follow=True)
    assert "ist voll" in voll.content.decode()
    admin_client.post(ziel, {**angaben, "senden": "1"})
    w.refresh_from_db()
    assert len(django_mail.outbox) == 1 and w.angebot_laeuft


def test_von_der_tafel_aus_anbieten_und_vormerken(admin_client, admin, lage, recht_geben,
                                                  benutzer_mit_rolle, anmelden):  # fmt: skip
    """Kundenseite: Die Tafel bietet von sich aus einen freien Platz an (mit Vorschau); für
    eine volle Kundengruppe geht nur Vormerken."""
    import re

    h = lage["h"]
    Haushalt.objects.filter(pk=h.pk).update(email="erika@example.org")
    seite = reverse("kunden:platz_anbieten", args=["100"])
    kunde = admin_client.get(reverse("kunden:haushalt", args=["100"])).content.decode()
    assert f'href="{seite}"' in kunde
    inhalt = admin_client.get(seite).content.decode()
    assert "Mi 10:00" in inhalt and "voll, nur vormerken" in inhalt  # Mi 14:00 ist voll
    assert "Parken" not in inhalt  # intern
    assert f'id="gruppe-{h.kundengruppe_id}"' not in inhalt  # die eigene steht nicht zur Wahl
    # geordnet nach Wochentag und Uhrzeit, mit den Tagen für die Auswahl darüber
    wahl = wechsel.gruppen_zur_wahl(h)
    folge = [(e["tage"][:1], e["gruppe"].uhrzeit) for e in wahl]
    assert folge == sorted(folge, key=lambda f: (["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"].index(
        f[0][0]) if f[0] else 9, f[1] or dt.time.max))  # fmt: skip
    assert wechsel.tage_der_gruppen(wahl)[0] == "Mo" and 'data-tage="Mi"' in inhalt
    # volle Gruppe: anbieten geht nicht
    voll = admin_client.post(seite, {"anbieten": "1", "gruppe": lage["mi14"].pk})
    assert "ist voll" in voll.content.decode() and not Wechselwunsch.objects.exists()
    # freie Gruppe: erst Vorschau, dann senden
    angaben = {"anbieten": "1", "gruppe": lage["mi10"].pk, "antwort": "Wir würden uns freuen."}
    vorschau = admin_client.post(seite, angaben).content.decode()
    assert "So bekommt der Kunde die E-Mail" in vorschau and "Wir würden uns freuen." in vorschau
    assert not django_mail.outbox and not Wechselwunsch.objects.exists()
    antwort = admin_client.post(seite, {**angaben, "senden": "1"}, follow=True)
    assert "Platz angeboten" in antwort.content.decode()
    w = Wechselwunsch.objects.get()
    assert w.art == "tafel" and w.wunsch.startswith("Angebot der Tafel:") and w.angebot_laeuft
    (post,) = django_mail.outbox
    assert post.to == ["erika@example.org"] and "Mi 10:00" in post.body
    assert "Angebot der Tafel" in admin_client.get(LISTE).content.decode()
    # solange der Vorgang offen ist, gibt es keinen zweiten
    assert "schon ein Vorgang offen" in admin_client.get(seite).content.decode()
    # der Kunde bestätigt: Umzug wie sonst auch
    schluessel = re.search(r"/kunden/wechsel/([\w-]+)/", post.body).group(1)
    Client().post(reverse("kunden:wechsel_angebot", args=[schluessel]), {"antwort": "ja"})
    h.refresh_from_db()
    assert h.kundengruppe == lage["mi10"]

    # Vormerken für die volle Gruppe: Vorgang ohne Mail, lässt sich später entscheiden
    django_mail.outbox.clear()
    angaben = {"vormerken": "1", "gruppe": lage["mi14"].pk, "antwort": "sobald etwas frei wird"}
    antwort = admin_client.post(seite, angaben, follow=True)
    assert "Vorgemerkt für Mi 14:00" in antwort.content.decode()
    v = Wechselwunsch.objects.get(status="offen")
    assert v.wunsch.startswith("Von der Tafel vorgemerkt:") and v.wunsch_gruppe == lage["mi14"]
    assert v.anmerkung == "sobald etwas frei wird" and not django_mail.outbox
    assert Notiz.objects.filter(kundennummer="100", text__startswith="Vorgemerkt für").exists()
    inhalt = admin_client.get(LISTE).content.decode()
    # an der Karte steht, wie voll die gewünschte Gruppe ist; in der Auswahl die freien Plätze
    assert "(voll)" in inhalt and '<span class="marke-warnung">voll</span>' in inhalt
    plaetze = wechsel.plaetze(lage["mi14"])
    assert plaetze["voll"] and f"{plaetze['belegt']} von {plaetze['maximum']} belegt" in inhalt
    assert "freie Plätze" in inhalt or "1 freier Platz" in inhalt
    assert [wechsel.platz_text(n) for n in (None, 0, 1, 3)] == [
        "", "voll", "1 freier Platz", "3 freie Plätze"]  # fmt: skip

    # ohne das Recht: kein Link, keine Seite
    konto = benutzer_mit_rolle("emil", "Büro")
    client = anmelden(Client(), konto)
    assert client.get(seite).status_code == 403


def test_angebot_steht_in_den_angaben_und_zusage_von_hand(admin_client, admin, lage, anmelden,
                                                          benutzer_mit_rolle):  # fmt: skip
    """Auf der Kundenseite steht unter „Angaben“, dass ein Platz angeboten wurde. Antwortet der
    Kunde nicht über den Link, sondern z. B. mit einer Mail, trägt die Verwaltung die Zusage ein."""
    from django.test import Client

    from apps.konten import rollen

    h = lage["h"]
    seite_url = reverse("kunden:haushalt", args=[h.kundennummer])
    assert "Angebotener Platz" not in admin_client.get(seite_url).content.decode()
    w, _schluessel, _post = _angebot(admin_client, admin, lage)
    seite = admin_client.get(seite_url).content.decode()
    assert "Angebotener Platz" in seite and "wartet auf Antwort" in seite
    assert "Mi 14:00" in seite and f"Antwort bis {w.angebot_bis:%d.%m.%Y}" in seite
    zusage = reverse("kunden:angebot_zusage", args=[w.pk])
    assert zusage in seite and "Zusage des Kunden eintragen" in seite
    # ohne das Recht: kein Knopf, kein Eintragen
    buero = anmelden(Client(), benutzer_mit_rolle("ohne", rollen.AUSGABESTELLE))
    assert buero.post(zusage).status_code == 403
    assert admin_client.get(zusage).status_code == 405
    django_mail.outbox.clear()
    antwort = admin_client.post(zusage, follow=True)
    assert "Zusage eingetragen" in antwort.content.decode()
    w.refresh_from_db()
    h.refresh_from_db()
    assert w.status == "genehmigt" and w.angebot_antwort == "ja"
    assert "Zusage des Kunden eingetragen" in w.entschieden_von
    assert h.kundengruppe == lage["mi14"]
    assert len(django_mail.outbox) == 1  # der Kunde bekommt die Bestätigung
    seite = admin_client.get(seite_url).content.decode()
    assert "vom Kunden bestätigt" in seite and "Zusage des Kunden eintragen" not in seite
    # ein zweites Mal geht nicht
    assert "gilt nicht mehr" in admin_client.post(zusage, follow=True).content.decode()
    # 15 Tage nach der Antwort steht das Angebot nicht mehr in den Angaben
    spaeter = timezone.localdate() + dt.timedelta(days=wechsel.ANGEBOT_ZEIGEN_TAGE + 1)
    assert wechsel.angebot_am_kunden(h.kundennummer, spaeter) is None


def _zweck(h, zweck):
    return list(Notiz.objects.filter(kundennummer=h.kundennummer, zweck=zweck)
                .values_list("text", flat=True))  # fmt: skip


def test_notizen_zum_wechsel_weg_nach_dem_ersten_besuch(admin, lage):
    """Alles zum Wechsel verschwindet, sobald der Kunde nach der Entscheidung wieder abgeholt hat –
    nur „Ausweis drucken“ bleibt, bis der Ausweis gedruckt ist (ADR 0173 Nachtrag)."""
    from apps.core.models import PapierkorbEintrag as Geloescht
    from apps.kunden.models import Abholung, fristen_anwenden

    h = lage["h"]
    heute = timezone.localdate()
    w = wechsel.vormerken(h, admin, lage["mi10"])
    Notiz.objects.create(kundennummer=h.kundennummer, text="Bringt Kühltasche mit")
    Abholung.objects.create(haushalt=h, datum=heute + dt.timedelta(days=1))
    fristen_anwenden()
    assert _zweck(h, Notiz.Zweck.WECHSEL)  # noch offen: bleibt trotz Besuch
    wechsel.genehmigen(w, admin, lage["mi10"])
    assert len(_zweck(h, Notiz.Zweck.WECHSEL)) == 2
    assert _zweck(h, Notiz.Zweck.AUSWEIS) == ["Ausweis drucken (Wechsel zu Mi 10:00)"]
    fristen_anwenden()  # Abholung am Tag nach der Entscheidung → weg, in den Papierkorb
    assert _zweck(h, Notiz.Zweck.WECHSEL) == []
    assert Geloescht.objects.filter(bezeichnung__startswith="Vorgemerkt für").exists()
    assert (
        _zweck(h, Notiz.Zweck.AUSWEIS) and Notiz.objects.filter(text__startswith="Bringt").exists()
    )
    # Ausweis gedruckt → „Ausweis drucken“ ist erledigt (mit dem Druck zurücknehmbar)
    an_stelle.ausweis_gedruckt([h], admin, merken=True)
    assert _zweck(h, Notiz.Zweck.AUSWEIS) == []
    an_stelle.druck_zuruecknehmen(an_stelle.letzte_drucke()[0], admin)
    assert _zweck(h, Notiz.Zweck.AUSWEIS) == ["Ausweis drucken (Wechsel zu Mi 10:00)"]


def test_zweiter_wechsel_ersetzt_die_notiz_ausweis_drucken(admin, lage):
    """Wechselt der Kunde noch einmal, bevor der Ausweis gedruckt ist, steht nur die jüngste
    Notiz „Ausweis drucken“ am Kunden; die überholte liegt im Papierkorb."""
    from apps.core.models import PapierkorbEintrag as Geloescht

    h = lage["h"]
    alt = h.kundengruppe
    wechsel.genehmigen(wechsel.vormerken(h, admin, lage["mi10"]), admin, lage["mi10"])
    assert _zweck(h, Notiz.Zweck.AUSWEIS) == ["Ausweis drucken (Wechsel zu Mi 10:00)"]
    h.refresh_from_db()
    wechsel.genehmigen(wechsel.vormerken(h, admin, alt), admin, alt)
    assert _zweck(h, Notiz.Zweck.AUSWEIS) == [f"Ausweis drucken (Wechsel zu {alt.name})"]
    assert Geloescht.objects.filter(
        bezeichnung__startswith="Ausweis drucken (Wechsel zu Mi"
    ).exists()


def test_wechsel_notizen_warten_auf_den_stichtag_und_den_besuch(admin, lage):
    from apps.kunden.models import Abholung

    h = lage["h"]
    heute = timezone.localdate()
    w = wechsel.vormerken(h, admin, lage["mi10"])
    wechsel.genehmigen(w, admin, lage["mi10"], ab=heute + dt.timedelta(days=7))
    Abholung.objects.create(haushalt=h, datum=heute + dt.timedelta(days=1))
    assert wechsel.erledigte_notizen() == []  # Wechsel noch geplant
    GeplanterWechsel.objects.update(erledigt_am=heute + dt.timedelta(days=7))
    assert wechsel.erledigte_notizen() == []  # Besuch lag vor dem Stichtag
    Abholung.objects.create(haushalt=h, datum=heute + dt.timedelta(days=8))
    assert len(wechsel.erledigte_notizen()) == 2
    # ohne Besuch nach der Notiz bleibt sie, auch wenn der Wunsch längst gelöscht ist
    andere = haushalt("101", lage["mi12"])
    Notiz.objects.create(kundennummer=andere.kundennummer, text="Will wechseln: x",
                         zweck=Notiz.Zweck.WECHSEL)  # fmt: skip
    assert {n.kundennummer for n in wechsel.erledigte_notizen()} == {h.kundennummer}


def test_ausweis_drucken_ohne_meldung_in_den_papierkorb(admin, lage):
    from apps.core.models import PapierkorbEintrag as Geloescht

    h = lage["h"]
    Notiz.objects.create(kundennummer=h.kundennummer, text="Ausweis drucken (Umzug zu Nord Mo)",
                         zweck=Notiz.Zweck.AUSWEIS)  # fmt: skip
    assert an_stelle.ausweis_gedruckt([h], admin, merken=True) == 0
    assert _zweck(h, Notiz.Zweck.AUSWEIS) == []
    assert Geloescht.objects.filter(bezeichnung__startswith="Ausweis drucken").exists()


def test_angebot_in_den_angaben_bis_zum_naechsten_besuch(admin_client, admin, lage):
    from apps.kunden.models import Abholung

    h = lage["h"]
    w, _schluessel, _post = _angebot(admin_client, admin, lage)
    wechsel.angebot_zusage_eintragen(w, admin)
    assert wechsel.angebot_am_kunden(h.kundennummer) is not None
    Abholung.objects.create(haushalt=h, datum=timezone.localdate())
    assert wechsel.angebot_am_kunden(h.kundennummer) is not None  # am selben Tag noch
    Abholung.objects.create(haushalt=h, datum=timezone.localdate() + dt.timedelta(days=1))
    assert wechsel.angebot_am_kunden(h.kundennummer) is None


def test_migration_kennzeichnet_alte_notizen():
    import importlib

    from django.apps import apps as django_apps

    m = importlib.import_module("apps.kunden.migrations.0066_notiz_zweck")
    for text in ("Will wechseln: früher", "Ausweis drucken (Umzug zu Nord)", "Kühltasche"):
        Notiz.objects.create(kundennummer="5", text=text)
    m.kennzeichnen(django_apps, None)
    assert dict(Notiz.objects.values_list("text", "zweck")) == {
        "Will wechseln: früher": "wechsel", "Ausweis drucken (Umzug zu Nord)": "ausweis",
        "Kühltasche": "",
    }  # fmt: skip


def test_angebot_im_rahmen_der_tafel_mit_logo(admin_client, admin, lage, tmp_path, settings):
    """Die Mail hat den Balken in der Farbe der Tafel mit Namen und Logo; das Logo hängt als
    eingebettetes Bild an der Mail (kein Abruf aus dem Internet)."""
    import io

    from django.core.files.base import ContentFile
    from PIL import Image

    from apps.core.models import TafelEinstellungen

    settings.MEDIA_ROOT = str(tmp_path)
    puffer = io.BytesIO()
    Image.new("RGB", (8, 8), "orange").save(puffer, "PNG")
    tafel = TafelEinstellungen.laden()
    tafel.name = "Tafel Musterstadt"
    tafel.logo.save("logo.png", ContentFile(puffer.getvalue()), save=True)
    _, _, post = _angebot(admin_client, admin, lage)
    html = post.alternatives[0][0]
    assert 'src="cid:tafel-logo"' in html and "Tafel Musterstadt" in html
    assert tafel.farben()["akzent"] in html
    nachricht = post.message().as_string()
    assert "Content-ID: <tafel-logo>" in nachricht and "multipart/related" in nachricht


def test_ablehnen_ohne_antwort_auf_das_angebot_sagt_es_deutlich(admin_client, admin, lage):
    """Hat der Kunde auf das Angebot nicht reagiert, steht das für den Einlass in der Notiz."""
    w, _, _ = _angebot(admin_client, admin, lage)
    Wechselwunsch.objects.filter(pk=w.pk).update(
        angebot_bis=timezone.localdate() - dt.timedelta(days=1))  # fmt: skip
    w.refresh_from_db()
    assert wechsel.keine_antwort(w)
    wechsel.ablehnen(w, admin)
    texte = _zweck(lage["h"], Notiz.Zweck.WECHSEL)
    assert "Kein Wechsel, da Kunde auf Mail nicht reagiert hat." in texte
    assert not any(t.startswith("Wechselwunsch abgelehnt") for t in texte)


def test_ablehnen_ohne_angebot_bleibt_wie_bisher(admin, lage):
    Kundengruppe.objects.filter(pk=lage["mi14"].pk).update(maximum=2)
    Haushalt.objects.filter(pk=lage["h"].pk).update(email="erika@example.org")
    lage["h"].refresh_from_db()
    w = wechsel.eintragen(lage["h"], admin, "uhrzeit", "spaeter", gruppe=lage["mi14"])
    assert not wechsel.keine_antwort(w)
    wechsel.ablehnen(w, admin)
    assert "Wechselwunsch abgelehnt." in _zweck(lage["h"], Notiz.Zweck.WECHSEL)


def test_fruehere_notizen_des_vorgangs_gehen_nach_14_tagen(admin, lage):
    """Ohne Besuch: „Will wechseln“ & Co. gehen 14 Tage nach der Entscheidung, die Entscheidung
    selbst bleibt bis zum nächsten Besuch."""
    h = lage["h"]
    Kundengruppe.objects.filter(pk=lage["mi14"].pk).update(maximum=2)
    Haushalt.objects.filter(pk=h.pk).update(email="erika@example.org")
    h.refresh_from_db()
    w = wechsel.eintragen(h, admin, "uhrzeit", "spaeter", gruppe=lage["mi14"])
    Notiz.objects.filter(kundennummer=h.kundennummer).update(
        erstellt_am=timezone.now() - dt.timedelta(days=1))  # fmt: skip
    wechsel.ablehnen(w, admin)
    heute = timezone.localdate()
    assert wechsel.erledigte_notizen(heute + dt.timedelta(days=13)) == []
    weg = wechsel.erledigte_notizen(heute + dt.timedelta(days=14))
    assert weg and all(n.text.startswith("Will wechseln") for n in weg)
    assert not any(n.text.startswith("Wechselwunsch abgelehnt") for n in weg)


def test_wechsel_in_geschlossene_ausgabestelle(admin_client, lage):
    """Hat die Ausgabestelle der neuen Gruppe gerade geschlossen, gilt der Wechsel ohne anderes
    Datum ab dem letzten Tag der Schließzeit; die Seiten sagen das dazu."""
    from apps.ausgabe.models import Schliesszeit

    heute = timezone.localdate()
    tage = lambda n: heute + dt.timedelta(days=n)  # noqa: E731
    Schliesszeit.objects.create(ausgabestelle=lage["st_nord"], von=tage(-2), bis=tage(5))
    Schliesszeit.objects.create(
        ausgabestelle=lage["st_nord"], von=tage(6), bis=tage(9)
    )  # anschließend
    Schliesszeit.objects.create(
        ausgabestelle=lage["st_zentrale"], von=tage(3), bis=tage(8)
    )  # erst später
    assert wechsel.geschlossen_bis() == {lage["st_nord"].pk: tage(9)}
    h = lage["h"]
    h.email = "erika@example.org"
    h.save()
    assert wechsel.angebot_pruefen(h, lage["nord"], None) == tage(9)
    assert wechsel.angebot_pruefen(h, lage["nord"], tage(1)) == tage(1)  # eigene Wahl bleibt
    assert wechsel.angebot_pruefen(h, lage["mi10"], None) == heute
    # Seite „Platz anbieten“: Hinweis an der Gruppe und Datum für das Skript
    seite = admin_client.get(reverse("kunden:platz_anbieten", args=["100"])).content.decode()
    assert f'data-zu-bis="{tage(9):%Y-%m-%d}"' in seite and "geschlossen bis" in seite
    # Wechselwünsche: die gewünschte Gruppe ist vorgewählt, das Datum steht auf dem Ende
    Wechselwunsch.objects.create(kundennummer="100", art="stelle", wunsch="Nord",
                                 wunsch_gruppe=lage["nord"])  # fmt: skip
    seite = admin_client.get(reverse("kunden:wechselwuensche")).content.decode()
    assert 'name="ab" id="ab-' in seite and f'value="{tage(9):%Y-%m-%d}"' in seite
