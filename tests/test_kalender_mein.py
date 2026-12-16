"""Mein Kalender (ADR 0253): private Termine, eigene Einsätze, Freigaben für Personen, alle
Mitarbeitenden und Mitglieder, Rolle Beisitzer, Erinnerungen. Alle Namen sind erfunden."""

import datetime as dt

import pytest
from django.contrib.auth.models import Group
from django.core import mail as django_mail
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.adressen.models import Adresse
from apps.core import push
from apps.core.models import MailEinstellungen, PapierkorbEintrag, TafelEinstellungen
from apps.kalender import erinnerungen, termine
from apps.kalender.models import Erinnerung, Kalender, Termin
from apps.konten import rollen
from apps.konten.models import Rolle
from apps.mitglieder.models import Mitglied

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def modul_an():
    t = TafelEinstellungen.laden()
    t.module = ["kalender", "fahrdienst", "dienstplan"]
    t.bundesland = "NW"
    t.save()


@pytest.fixture
def gesendet(monkeypatch):
    liste = []
    monkeypatch.setattr(push, "an_benutzer", lambda b, titel, text, link="", kennung="":
                        liste.append((b.username, text, link)) or 1)  # fmt: skip
    return liste


def _termin(kalender, titel, beginn, **k):
    ende = beginn + dt.timedelta(hours=1)
    return Termin.objects.create(
        kalender=kalender, uid=f"{titel}@test", titel=titel, beginn=beginn, ende=ende, **k
    )


def test_rechte_und_rolle_beisitzer():
    """Alle Rollen von Personen haben „Mein Kalender“, die Konten der Ausgabestellen und der
    Kiosk nicht; die neue Rolle „Beisitzer“ hat nur dieses Recht."""
    rechte = {r.gruppe.name: set(r.rechte) for r in Rolle.objects.select_related("gruppe")}
    for name in (rollen.BUERO, rollen.AUFNAHME, rollen.VERTEILUNG, rollen.FAHRER,
                 rollen.BEIFAHRER, rollen.PERSONAL):  # fmt: skip
        assert "kalender.mein" in rechte[name], name
    for name in (rollen.AUSGABESTELLE, rollen.KIOSK):
        assert "kalender.mein" not in rechte[name], name
    assert rechte[rollen.BEISITZER] == {"kalender.mein"}
    assert rollen.BEISITZER in rollen.MITGELIEFERT


def test_privater_kalender_nur_fuer_die_person(client, anmelden, admin, benutzer_mit_rolle):
    """Private Termine sieht nur, wem der Kalender gehört – der Admin auch nicht, weder im
    Kalender noch im Papierkorb."""
    erika = benutzer_mit_rolle("erika", rollen.VERTEILUNG)
    anmelden(client, erika)
    seite = client.get(reverse("kalender:termin_neu")).content.decode()
    assert "Privat (nur für mich)" in seite
    privat = termine.privater(erika)
    antwort = client.post(reverse("kalender:termin_neu"), {
        "kalender": privat.pk, "titel": "Zahnarzt", "tag": "2026-12-15", "von": "09:00",
        "erinnern": "1440",
    })  # fmt: skip
    assert antwort.status_code == 302
    t = Termin.objects.get(titel="Zahnarzt")
    assert t.erinnern == 1440
    assert (
        "Zahnarzt" in client.get(reverse("kalender:start") + "?datum=2026-12-15").content.decode()
    )

    chefin = anmelden(Client(), admin)
    assert privat not in termine.sichtbare(admin)
    assert chefin.get(reverse("kalender:termin", args=[t.pk])).status_code == 404
    assert "Zahnarzt" not in chefin.get(
        reverse("kalender:start") + "?datum=2026-12-15").content.decode()  # fmt: skip
    assert "Privat" not in chefin.get(reverse("kalender:einrichten")).content.decode()
    assert chefin.get(reverse("kalender:kalender", args=[privat.pk])).status_code == 404

    # Löschen geht nicht in den Papierkorb (dort sähe ihn der Admin)
    client.post(reverse("kalender:termin_loeschen", args=[t.pk]))
    assert not Termin.objects.filter(pk=t.pk).exists()
    assert not PapierkorbEintrag.objects.exists()


def test_ausgabestelle_hat_keinen_kalender(benutzer_mit_rolle):
    stelle = benutzer_mit_rolle("tablet", rollen.AUSGABESTELLE)
    assert not termine.hat_kalender(stelle)
    assert termine.eintragbare(stelle) == [] and termine.privater(stelle) is None


def test_freigaben(benutzer_mit_rolle):
    """Für Personen, alle Mitarbeitenden, alle Mitglieder oder Rollen – auch die Beisitzer, die
    nur „Mein Kalender“ haben."""
    vorstand = Group.objects.create(name="Vorstand")
    beisitzer = benutzer_mit_rolle("bernd", rollen.BEISITZER)
    fahrer = benutzer_mit_rolle("max", rollen.FAHRER)
    buero = benutzer_mit_rolle("bea", rollen.BUERO)
    offen = Kalender.objects.create(name="Allgemein")  # ohne Freigabe: alle mit „Kalender sehen“
    sitzung = Kalender.objects.create(name="Vorstandssitzungen")
    sitzung.sehen.add(vorstand, Group.objects.get(name=rollen.BEISITZER))
    verein = Kalender.objects.create(name="Verein", fuer_alle=True)
    persoenlich = Kalender.objects.create(name="Max und Bea")
    persoenlich.personen.add(fahrer, buero)
    mitglieder = Kalender.objects.create(name="Mitgliederversammlung", fuer_mitglieder=True)

    assert set(termine.sichtbare(beisitzer)) == {sitzung, verein}
    assert set(termine.sichtbare(fahrer)) == {verein, persoenlich}
    assert set(termine.sichtbare(buero)) == {offen, verein, persoenlich}

    adresse = Adresse.objects.create(art=Adresse.Art.PERSON, vorname="Max", nachname="Probe")
    m = Mitglied.objects.create(adresse=adresse, nummer="7", art="Aktives Mitglied",
                                eintritt=dt.date(2020, 1, 1), benutzer=fahrer)  # fmt: skip
    assert mitglieder in termine.sichtbare(fahrer)
    m.austritt = timezone.localdate() - dt.timedelta(days=1)
    m.save()
    assert mitglieder not in termine.sichtbare(fahrer)
    # Wer Kalender einrichtet, sieht alle gemeinsamen – bekommt aber nur die Erinnerungen der
    # freigegebenen
    assert {b.username for b in erinnerungen.empfaenger(sitzung)} == {"bernd"}


def test_kalender_einrichten_mit_freigabe(admin_client, benutzer_mit_rolle):
    fahrer = benutzer_mit_rolle("max", rollen.FAHRER)
    antwort = admin_client.post(reverse("kalender:kalender_neu"), {
        "name": "Vorstand", "farbe": "0", "personen": [fahrer.pk], "fuer_mitglieder": "on",
        "mail_erinnern": "on",
    })  # fmt: skip
    assert antwort.status_code == 302
    k = Kalender.objects.get(name="Vorstand")
    assert list(k.personen.all()) == [fahrer] and k.fuer_mitglieder and k.mail_erinnern
    assert (
        "alle Mitglieder, max" in admin_client.get(reverse("kalender:einrichten")).content.decode()
    )


def test_eigene_fahrten_und_dienste(benutzer_mit_rolle, client, anmelden):
    """Fahrten aus dem Fahrerplan stehen in „Mein Kalender“, nur zum Lesen."""
    from apps.fahrdienst.models import Besetzung, Tour

    max_ = benutzer_mit_rolle("max", rollen.FAHRER)
    ich = Adresse.objects.create(art=Adresse.Art.PERSON, vorname="Max", nachname="Probe",
                                 konto=max_)  # fmt: skip
    tour = Tour.objects.create(name="Nordtour", plaetze=2)
    Besetzung.objects.create(tour=tour, wochentag="Mi", platz=1, person=ich)
    liste = termine.eintraege(max_, dt.date(2026, 11, 9), dt.date(2026, 11, 16))
    assert [(e.titel, e.beginn.date(), e.ganztags) for e in liste] == [
        ("Fahrdienst: Nordtour (Fahrer)", dt.date(2026, 11, 11), True)
    ]
    assert liste[0].quelle == "Meine Einsätze: Fahrdienst" and not liste[0].verschieben
    assert ("e:fahrdienst", "Meine Einsätze: Fahrdienst", "grau") in termine.quellen(max_)
    # nur „Mein Kalender“: keine Schließzeiten
    assert "schliesszeiten" not in {q[0] for q in termine.quellen(max_)}
    anmelden(client, max_)
    seite = client.get(reverse("kalender:start") + "?datum=2026-11-11&ansicht=woche")
    assert "Nordtour" in seite.content.decode()
    # ohne Konto im Fahrdienst keine Quelle
    assert "e:fahrdienst" not in {q[0] for q in termine.quellen(benutzer_mit_rolle("bea"))}


def test_menue_mein_kalender(client, anmelden, benutzer_mit_rolle):
    anmelden(client, benutzer_mit_rolle("bernd", rollen.BEISITZER))
    seite = client.get(reverse("core:start")).content.decode()
    assert "Mein Kalender" in seite and reverse("kalender:termin_neu") in seite
    assert 'id="start-kalender"' in seite  # Knopf im Schnellzugriff, auch ohne „Kalender sehen“
    stelle = anmelden(Client(), benutzer_mit_rolle("tablet", rollen.AUSGABESTELLE))
    assert 'id="start-kalender"' not in stelle.get(reverse("core:start")).content.decode()


def test_erinnerung_eule_push_und_mail(benutzer_mit_rolle, gesendet, client, anmelden):
    m = MailEinstellungen.laden()
    m.server, m.absender = "smtp.example.org", "tafel@example.org"
    m.save()
    beisitzer = benutzer_mit_rolle("bernd", rollen.BEISITZER)
    beisitzer.email = "bernd@example.org"
    beisitzer.save()
    k = Kalender.objects.create(name="Vorstand", mail_erinnern=True)
    k.sehen.add(Group.objects.get(name=rollen.BEISITZER))
    # relativ zu heute: die Eule zeigt nur Termine, die nicht lange vorbei sind
    heute = timezone.localdate()
    jetzt = timezone.make_aware(dt.datetime.combine(heute, dt.time(18, 0)))
    beginn = timezone.make_aware(dt.datetime.combine(heute + dt.timedelta(days=1), dt.time(17, 0)))
    t = _termin(k, "Vorstandssitzung", beginn, erinnern=1440, ort="Büro")
    _termin(k, "Ohne Erinnerung", jetzt + dt.timedelta(hours=2))
    assert erinnerungen.senden(jetzt - dt.timedelta(hours=2)) == 0  # noch zu früh
    assert erinnerungen.senden(jetzt) == 1
    assert gesendet == [("bernd", "morgen 17:00: Vorstandssitzung (Büro)",
                         reverse("kalender:termin", args=[t.pk]))]  # fmt: skip
    assert len(django_mail.outbox) == 1 and "Vorstandssitzung" in django_mail.outbox[0].subject
    assert erinnerungen.senden(jetzt + dt.timedelta(minutes=5)) == 0  # nichts doppelt
    assert len(gesendet) == 1 and len(django_mail.outbox) == 1

    anmelden(client, beisitzer)
    eule = client.get(reverse("kalender:erinnerungen")).content.decode()
    assert "Vorstandssitzung" in eule
    e = Erinnerung.objects.get()
    eule = client.post(reverse("kalender:erinnerungen_gelesen"), {"erinnerung": e.pk},
                       headers={"HX-Request": "true"}).content.decode()  # fmt: skip
    assert "Vorstandssitzung" not in eule and Erinnerung.objects.get().gelesen
    # nach einer Woche vergessen
    erinnerungen.senden(jetzt + dt.timedelta(days=9))
    assert not Erinnerung.objects.exists()


def test_erinnerung_abschalten_und_privat_ohne_mail(benutzer_mit_rolle, gesendet, client,
                                                    anmelden):  # fmt: skip
    erika = benutzer_mit_rolle("erika", rollen.VERTEILUNG)
    erika.email = "erika@example.org"
    erika.save()
    privat = termine.privater(erika, anlegen=True)
    privat.mail_erinnern = True  # gilt für private Kalender nie
    privat.save()
    jetzt = timezone.make_aware(dt.datetime(2026, 12, 14, 8, 0))
    _termin(privat, "Zahnarzt", jetzt + dt.timedelta(minutes=30), erinnern=60)
    anmelden(client, erika)
    client.post(reverse("kalender:erinnerungen_wunsch"), {"erinnern": "0"})
    assert not erinnerungen.wuenscht(erika)
    assert erinnerungen.senden(jetzt) == 1
    assert gesendet == [] and django_mail.outbox == []
    assert "Zahnarzt" not in client.get(reverse("kalender:erinnerungen")).content.decode()
    assert 'name="erinnern" value="1">' in client.get(reverse("konten:mein_konto")).content.decode()


def test_erinnerung_an_serie(benutzer_mit_rolle, gesendet):
    bea = benutzer_mit_rolle("bea", rollen.BUERO)
    k = Kalender.objects.create(name="Allgemein")
    erster = timezone.make_aware(dt.datetime(2026, 12, 1, 10, 0))
    _termin(k, "Teamrunde", erster, erinnern=60, wiederholung="FREQ=WEEKLY")
    assert erinnerungen.senden(timezone.make_aware(dt.datetime(2026, 12, 15, 9, 30))) == 1
    assert Erinnerung.objects.get().beginn == timezone.make_aware(dt.datetime(2026, 12, 15, 10))
    assert gesendet[0][0] == bea.username and gesendet[0][1] == "heute 10:00: Teamrunde"


def test_auskunft_mit_privaten_terminen(benutzer_mit_rolle):
    from apps.kalender.modul import auskunft_mitarbeiter

    erika = benutzer_mit_rolle("erika", rollen.VERTEILUNG)
    _termin(termine.privater(erika, anlegen=True), "Zahnarzt", timezone.now())

    class Pdf:
        text = []

        def ueberschrift(self, t):
            self.text.append(t)

        def absatz(self, t, klein=False):
            self.text.append(t)

        def tabelle(self, kopf, zeilen, **k):
            self.text += [" ".join(z) for z in zeilen]

    pdf = Pdf()
    auskunft_mitarbeiter(erika, pdf)
    assert any("Zahnarzt" in t for t in pdf.text)


def test_einsaetze_in_eigenem_kalender(benutzer_mit_rolle, client, anmelden):
    """Meine Einsätze lassen sich in einen vorhandenen Kalender legen (ADR 0258): dort mit dessen
    Name und Farbe, keine eigene Zeile mehr, mit dem Kalender ein- und ausgeblendet."""
    from apps.fahrdienst.models import Besetzung, Tour

    max_ = benutzer_mit_rolle("max", rollen.FAHRER)
    ich = Adresse.objects.create(art=Adresse.Art.PERSON, vorname="Max", nachname="Probe",
                                 konto=max_)  # fmt: skip
    tour = Tour.objects.create(name="Nordtour", plaetze=2)
    Besetzung.objects.create(tour=tour, wochentag="Mi", platz=1, person=ich)
    privat = termine.privater(max_, anlegen=True)
    fremd = Kalender.objects.create(name="Vorstand", besitzer=benutzer_mit_rolle("bea"))
    woche = (dt.date(2026, 11, 9), dt.date(2026, 11, 16))

    assert not termine.einsaetze_zuordnen(max_, "e:fahrdienst", f"k{fremd.pk}")
    assert not termine.einsaetze_zuordnen(max_, "e:gibtsnicht", f"k{privat.pk}")
    assert termine.einsaetze_zuordnen(max_, "e:fahrdienst", f"k{privat.pk}")
    assert "e:fahrdienst" not in {q[0] for q in termine.quellen(max_)}
    (e,) = termine.eintraege(max_, *woche)
    assert (e.quelle, e.farbe, e.kennung) == ("Privat", "6", f"k{privat.pk}")
    assert termine.eintraege(max_, *woche, {f"k{privat.pk}"}) == []

    # Auf „Mein Konto“ wählbar; leer = wieder eigene Zeile
    anmelden(client, max_)
    seite = client.get(reverse("konten:mein_konto")).content.decode()
    assert "Meine Einsätze im Kalender" in seite and "im Kalender „Privat“" in seite
    client.post(reverse("kalender:einsaetze"), {"quelle": "e:fahrdienst", "ziel": ""})
    max_.refresh_from_db()
    assert termine.einsaetze_ziele(max_) == {}
    assert termine.eintraege(max_, *woche)[0].quelle == "Meine Einsätze: Fahrdienst"
    antwort = client.post(reverse("kalender:einsaetze"),
                          {"quelle": "e:fahrdienst", "ziel": f"k{privat.pk}"})  # fmt: skip
    assert antwort.status_code == 302
    max_.refresh_from_db()
    assert termine.einsaetze_ziele(max_) == {"e:fahrdienst": f"k{privat.pk}"}
    # Kalender gelöscht oder nicht mehr sichtbar: wieder eigene Zeile
    privat.delete()
    max_.refresh_from_db()
    assert "e:fahrdienst" in {q[0] for q in termine.quellen(max_)}
