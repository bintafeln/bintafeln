import datetime as dt
from decimal import Decimal as D

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.konten import personal, rollen, verwaltung
from apps.personal import arbeitszeit, berechnung
from apps.personal.forms import ArbeitszeitEinstellungenForm, ZeitbuchungForm
from apps.personal.models import Arbeitsvertrag, ArbeitszeitEinstellungen, Zeitbuchung

pytestmark = pytest.mark.django_db


def zeit(tag, uhr):
    """Ortszeit am Tag `tag` (datetime.date) um `uhr` ('HH:MM')."""
    stunde, minute = map(int, uhr.split(":"))
    return dt.datetime.combine(tag, dt.time(stunde, minute), timezone.get_current_timezone())


TAG = dt.date(2026, 10, 20)


@pytest.fixture
def fest(benutzer_mit_rolle):
    b = benutzer_mit_rolle("kim", rollen.AUSGABESTELLE)
    b.beschaeftigung = b.Beschaeftigung.FEST
    b.save()
    return b


@pytest.fixture
def ehrenamt(benutzer_mit_rolle):
    return benutzer_mit_rolle("eli", rollen.AUSGABESTELLE)


def buchen(benutzer, von, bis=None, tag=TAG):
    return Zeitbuchung.objects.create(
        benutzer=benutzer, beginn=zeit(tag, von), ende=zeit(tag, bis) if bis else None
    )


def einstellen(**werte):
    e = ArbeitszeitEinstellungen.laden()
    for k, v in werte.items():
        setattr(e, k, v)
    e.save()


# --- Rechenregeln -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("zeiten", "netto", "abzug"),
    [
        ([("08:00", "14:00")], D("6"), D("0")),  # genau 6 Stunden: keine Pause nötig
        ([("08:00", "15:00")], D("6.5"), D("0.5")),
        ([("08:00", "12:00"), ("12:30", "15:00")], D("6.5"), D("0")),  # Pause gestempelt
        ([("08:00", "12:00"), ("12:10", "15:00")], D("6.5"), D("0.3333")),  # zu kurz
        ([("07:00", "17:00")], D("9.25"), D("0.75")),
    ],
)
def test_pausen_nach_arbzg(fest, zeiten, netto, abzug):
    for von, bis in zeiten:
        buchen(fest, von, bis)
    tag = berechnung.arbeitstage_aus(fest.zeitbuchungen.all())[0]
    assert round(tag.netto, 2) == round(netto, 2)
    assert round(tag.pause_abzug, 4) == abzug


def test_ohne_automatische_pause_und_offene_buchung(fest):
    buchen(fest, "07:00", "17:00")
    buchen(fest, "18:00")
    tag = berechnung.arbeitstage_aus(fest.zeitbuchungen.all(), pausen_automatisch=False)[0]
    assert (tag.netto, tag.pause_abzug, len(tag.buchungen)) == (D("10"), 0, 2)
    assert fest.zeitbuchungen.first().stunden == 0  # offen
    assert str(fest.zeitbuchungen.first()) == "Arbeitszeit ab 20.10.2026 18:00"


def test_stundenkonto_zaehlt_gestempelte_zeit(fest):
    Arbeitsvertrag.objects.create(benutzer=fest, beginn=TAG, wochenstunden=D("40"))
    buchen(fest, "08:00", "17:00")  # 9 Stunden, 30 Minuten Pause
    monat = berechnung.stundenkonto(fest, 2026, TAG).monate[0]
    assert (monat.soll, monat.gestempelt, monat.saldo) == (D("8"), D("8.5"), D("0.5"))


# --- Stempeln ----------------------------------------------------------------------------


def test_darf_stempeln(fest, ehrenamt, client):
    from django.contrib.auth.models import AnonymousUser

    assert arbeitszeit.darf_stempeln(fest) and not arbeitszeit.darf_stempeln(ehrenamt)
    assert not arbeitszeit.darf_stempeln(AnonymousUser())
    einstellen(ehrenamtliche_stempeln=True)
    assert arbeitszeit.darf_stempeln(ehrenamt)
    fest.is_active = False
    assert not arbeitszeit.darf_stempeln(fest)


def test_konto_der_ausgabestelle_erfasst_keine_arbeitszeit(benutzer_mit_rolle, client, anmelden):
    """Das Einlass-Tablet ist keine Person: kein Stempeln, kein „Meine Arbeitszeit“ im Menü –
    auch nicht, wenn die Tafel Ehrenamtliche stempeln lässt oder es von Hand eingeschaltet ist."""
    from apps.kunden.models import Ausgabestelle

    einstellen(aktiv=True, ehrenamtliche_stempeln=True)
    konto = benutzer_mit_rolle("ausgabe-nord", rollen.AUSGABESTELLE)
    konto.stelle = Ausgabestelle.objects.create(name="Nord")
    konto.save()
    assert not arbeitszeit.erfasst(konto) and not arbeitszeit.darf_stempeln(konto)
    konto.zeiterfassung = konto.Zeiterfassung.AN
    assert not arbeitszeit.erfasst(konto)
    konto.zeiterfassung = ""
    konto.save()
    anmelden(client, konto)
    assert "Meine Arbeitszeit" not in client.get(reverse("core:start")).content.decode()


def test_kommen_und_gehen(fest):
    jetzt = zeit(TAG, "08:00")
    b = arbeitszeit.kommen(fest, jetzt)
    with pytest.raises(arbeitszeit.StempelFehler, match="schon eingestempelt"):
        arbeitszeit.kommen(fest, jetzt)
    assert arbeitszeit.gehen(fest, zeit(TAG, "12:00")).stunden == D("4")
    with pytest.raises(arbeitszeit.StempelFehler, match="Kein offenes"):
        arbeitszeit.gehen(fest, zeit(TAG, "12:05"))
    b.refresh_from_db()
    assert b.ende == zeit(TAG, "12:00")
    # Gleich wieder gehen: mindestens eine Minute
    arbeitszeit.kommen(fest, zeit(TAG, "13:00"))
    assert arbeitszeit.gehen(fest, zeit(TAG, "13:00")).ende == zeit(TAG, "13:01")


def test_vergessenes_gehen(fest):
    alt = arbeitszeit.kommen(fest, zeit(TAG, "08:00"))
    morgen = zeit(TAG + dt.timedelta(days=1), "08:00")
    assert arbeitszeit.laufend(fest, morgen) is None
    assert list(arbeitszeit.vergessen(fest, morgen)) == [alt]
    neu = arbeitszeit.kommen(fest, morgen)  # neuer Tag trotz offenem Vortag
    assert arbeitszeit.gehen(fest, morgen + dt.timedelta(hours=1)) == neu
    alt.refresh_from_db()
    assert alt.ende is None


def test_ueberschneidung(fest):
    buchen(fest, "08:00", "12:00")
    offen = buchen(fest, "14:00")
    assert arbeitszeit.ueberschneidung(Zeitbuchung(benutzer=fest, beginn=zeit(TAG, "11:00")))
    neu = Zeitbuchung(benutzer=fest, beginn=zeit(TAG, "12:00"), ende=zeit(TAG, "13:00"))
    assert arbeitszeit.ueberschneidung(neu) is None
    neu.ende = zeit(TAG, "15:00")
    assert arbeitszeit.ueberschneidung(neu) == offen
    vorher = Zeitbuchung(benutzer=fest, beginn=zeit(TAG, "06:00"), ende=zeit(TAG, "07:00"))
    assert arbeitszeit.ueberschneidung(vorher) is None


def test_meine_arbeitszeit_seite(client, admin, anmelden, fest):
    anmelden(client, fest)
    url = reverse("personal:meine_arbeitszeit")
    seite = client.get(url).content.decode()
    assert "Nicht eingestempelt" in seite and "Meine Arbeitszeit</a>" in seite
    assert "Stundenkonto" not in seite  # ohne Vertrag kein Konto
    antwort = client.post(reverse("personal:stempeln"), {"aktion": "kommen"}, follow=True)
    assert "Kommen um" in antwort.content.decode() and "Eingestempelt seit" in (
        antwort.content.decode()
    )
    doppelt = client.post(reverse("personal:stempeln"), {"aktion": "kommen"}, follow=True)
    assert "schon eingestempelt" in doppelt.content.decode()
    gehen = client.post(reverse("personal:stempeln"), {"aktion": "gehen"}, follow=True)
    assert "Gehen um" in gehen.content.decode()
    Arbeitsvertrag.objects.create(benutzer=fest, beginn=TAG, wochenstunden=D("20"))
    Zeitbuchung.objects.create(benutzer=fest, beginn=timezone.now() - dt.timedelta(days=2))
    seite = client.get(url).content.decode()
    assert "Stundenkonto" in seite and "fehlt das „Gehen“" in seite
    vormonat = client.get(url, {"monat": "2026-01"}).content.decode()
    assert "Keine Zeiten in diesem Monat" in vormonat and "Januar 2026" in vormonat


def test_ehrenamtliche_ohne_freigabe(client, admin, anmelden, ehrenamt):
    anmelden(client, ehrenamt)
    assert "Meine Arbeitszeit" not in client.get(reverse("core:start")).content.decode()
    assert client.get(reverse("personal:meine_arbeitszeit")).status_code == 403
    assert client.post(reverse("personal:stempeln"), {"aktion": "kommen"}).status_code == 403


# --- Korrektur durch das Personal ---------------------------------------------------------


def test_nachtragen_korrigieren_loeschen(admin_client, fest):
    url = reverse("personal:zeit_neu", args=[fest.pk])
    assert "Zeit nachtragen" in admin_client.get(url).content.decode()
    daten = {"datum": "2026-10-20", "kommen": "08:00", "gehen": "16:00", "bemerkung": "vergessen"}
    antwort = admin_client.post(url, daten)
    assert antwort.url.endswith("?monat=2026-10")
    b = Zeitbuchung.objects.get()
    assert (b.stunden, b.korrigiert_von, b.bemerkung) == (D("8"), "chefin", "vergessen")

    zweite = admin_client.post(url, daten | {"kommen": "09:00"}).content.decode()
    assert "Überschneidet sich" in zweite
    bearbeiten = reverse("personal:zeit", args=[fest.pk, b.pk])
    assert 'value="08:00"' in admin_client.get(bearbeiten).content.decode()
    falsch = admin_client.post(bearbeiten, daten | {"gehen": "07:00"}).content.decode()
    assert "muss nach „Kommen“ liegen" in falsch
    admin_client.post(bearbeiten, daten | {"gehen": ""})
    b.refresh_from_db()
    assert b.ende is None

    unvollstaendig = admin_client.post(url, {"datum": "2026-10-20"}).content.decode()
    assert "Pflichtfeld" in unvollstaendig or "erforderlich" in unvollstaendig

    seite = admin_client.get(reverse("personal:zeiten", args=[fest.pk]), {"monat": "2026-10"})
    assert "korrigiert von chefin" in seite.content.decode()
    admin_client.post(reverse("personal:zeit_loeschen", args=[fest.pk, b.pk]))
    assert not Zeitbuchung.objects.exists()


def test_form_mit_bestehender_buchung(fest):
    b = buchen(fest, "08:00")
    form = ZeitbuchungForm(buchung=b)
    assert form.initial["gehen"] is None and form.initial["kommen"] == dt.time(8, 0)


def test_liste_zeigt_vergessene(admin_client, ehrenamt):
    einstellen(ehrenamtliche_stempeln=True)
    Zeitbuchung.objects.create(benutzer=ehrenamt, beginn=timezone.now() - dt.timedelta(days=2))
    seite = admin_client.get(reverse("personal:liste")).content.decode()
    assert "Fehlendes „Gehen“" in seite and "eli" in seite
    person = admin_client.get(reverse("personal:zeiten", args=[ehrenamt.pk])).content.decode()
    assert "Fehlendes „Gehen“" in person


def test_einstellungen(admin_client, client, anmelden, fest):
    url = reverse("personal:arbeitszeit_einstellungen")
    assert "Arbeitszeiterfassung" in admin_client.get(url).content.decode()
    admin_client.post(url, {"offen_hoechstens_stunden": "10"})
    e = ArbeitszeitEinstellungen.laden()
    assert (e.offen_hoechstens_stunden, e.pausen_automatisch, str(e)) == (
        10, False, "Einstellungen Arbeitszeit"
    )  # fmt: skip
    anmelden(client, fest)
    assert client.get(url).status_code == 403


def test_einzelne_ehrenamtliche_auswaehlen(admin_client, benutzer_mit_rolle, ehrenamt, fest):
    """In den Einstellungen wählt man aus, welche Ehrenamtlichen stempeln."""
    url = reverse("personal:arbeitszeit_einstellungen")
    andere = benutzer_mit_rolle("emil", rollen.AUSGABESTELLE)
    nie = benutzer_mit_rolle("erna", rollen.AUSGABESTELLE)
    nie.zeiterfassung = "aus"
    nie.save()
    seite = admin_client.get(url).content.decode()
    assert "Diese Ehrenamtlichen stempeln" in seite
    assert f'value="{ehrenamt.pk}"' in seite and f'value="{fest.pk}"' not in seite  # nur Ehrenamt
    daten = {"aktiv": "on", "offen_hoechstens_stunden": "14"}
    admin_client.post(url, daten | {"stempelnde": [ehrenamt.pk]})
    for b in (ehrenamt, andere, nie):
        b.refresh_from_db()
    assert arbeitszeit.erfasst(ehrenamt) and not arbeitszeit.erfasst(andere)
    assert (ehrenamt.zeiterfassung, andere.zeiterfassung, nie.zeiterfassung) == ("an", "", "aus")
    assert ArbeitszeitEinstellungenForm().fields["stempelnde"].initial == [ehrenamt]
    # Häkchen weg: wieder wie die Tafel; „stempelt nicht“ bleibt
    admin_client.post(url, daten | {"stempelnde": [andere.pk]})
    for b in (ehrenamt, andere, nie):
        b.refresh_from_db()
    assert (ehrenamt.zeiterfassung, andere.zeiterfassung, nie.zeiterfassung) == ("", "an", "aus")
    # Konten der Ausgabestellen stehen nicht in der Liste; gleiche Namen bekommen den Benutzernamen
    from apps.kunden.models import Ausgabestelle

    konto = benutzer_mit_rolle("ausgabe-nord", rollen.AUSGABESTELLE)
    konto.stelle = Ausgabestelle.objects.create(name="Nord")
    konto.save()
    for b in (ehrenamt, andere):
        b.first_name, b.last_name = "Eli", "Muster"
        b.save()
    seite = admin_client.get(url).content.decode()
    assert f'value="{konto.pk}"' not in seite
    assert "Eli Muster (eli)" in seite and "Eli Muster (emil)" in seite and "(erna)" not in seite
    # eine fest angestellte Person lässt sich hier nicht auswählen
    assert admin_client.post(url, daten | {"stempelnde": [fest.pk]}).status_code == 200
    andere.refresh_from_db()
    assert andere.zeiterfassung == "an"


def test_loeschfrist_entfernt_zeiten(admin, fest):
    buchen(fest, "08:00", "12:00")
    verwaltung.sperren(admin, fest)
    fest.__class__.objects.filter(pk=fest.pk).update(
        gesperrt_am=timezone.now() - dt.timedelta(days=5 * 365)
    )
    assert personal.stammdaten_leeren() == 1
    assert not Zeitbuchung.objects.exists()


def test_pause_stempeln(client, admin, anmelden, fest):
    anmelden(client, fest)
    url = reverse("personal:meine_arbeitszeit")
    client.post(reverse("personal:stempeln"), {"aktion": "kommen"})
    seite = client.get(url).content.decode()
    assert 'value="pause"' in seite and 'value="gehen"' in seite
    pause = client.post(reverse("personal:stempeln"), {"aktion": "pause"}, follow=True)
    inhalt = pause.content.decode()
    assert "Pause ab" in inhalt and "Pause beenden</button>" in inhalt
    assert arbeitszeit.in_pause(fest) is not None
    weiter = client.post(reverse("personal:stempeln"), {"aktion": "kommen"}, follow=True)
    assert "Eingestempelt seit" in weiter.content.decode() and Zeitbuchung.objects.count() == 2
    assert arbeitszeit.in_pause(fest) is None  # eingestempelt
    # Nach „Gehen“ ist es keine Pause: wieder „Kommen“ statt „Pause beenden“
    gehen = client.post(reverse("personal:stempeln"), {"aktion": "gehen"}, follow=True)
    inhalt = gehen.content.decode()
    assert "Gehen um" in inhalt and "Pause beenden</button>" not in inhalt
    assert ">Kommen</button>" in inhalt and arbeitszeit.in_pause(fest) is None
    assert arbeitszeit.stand(fest)[1] == [("kommen", "Kommen")]
    assert not Zeitbuchung.objects.order_by("-ende", "-pk").first().pause
    # Gestern gearbeitet: heute ist es keine Pause, sondern einfach „Kommen“
    Zeitbuchung.objects.all().delete()
    gestern = timezone.now() - dt.timedelta(days=1)
    Zeitbuchung.objects.create(benutzer=fest, beginn=gestern - dt.timedelta(hours=2), ende=gestern)
    assert arbeitszeit.in_pause(fest) is None


def test_korrektur_mit_pause(admin_client, fest):
    url = reverse("personal:zeit_neu", args=[fest.pk])
    seite = admin_client.get(url).content.decode()
    assert 'class="zeit-raster"' in seite and "Pause von" in seite
    daten = {"datum": "2026-10-20", "kommen": "08:00", "pause_von": "12:00",
             "pause_bis": "12:30", "gehen": "16:30", "bemerkung": "nachgetragen"}  # fmt: skip
    ohne_gehen = admin_client.post(url, daten | {"gehen": ""}).content.decode()
    assert "„Pause von“, „Pause bis“ und „Gehen“" in ohne_gehen
    falsch = admin_client.post(url, daten | {"pause_von": "07:00"}).content.decode()
    assert "zwischen „Kommen“ und „Gehen“" in falsch
    assert not Zeitbuchung.objects.exists()
    antwort = admin_client.post(url, daten, follow=True)
    assert "mit Pause gespeichert" in antwort.content.decode()
    zeiten = [
        (
            timezone.localtime(b.beginn).strftime("%H:%M"),
            timezone.localtime(b.ende).strftime("%H:%M"),
            b.korrigiert_von,
        )
        for b in Zeitbuchung.objects.order_by("beginn")
    ]
    assert zeiten == [("08:00", "12:00", "chefin"), ("12:30", "16:30", "chefin")]  # fmt: skip
    tag = berechnung.arbeitstage_aus(Zeitbuchung.objects.all())[0]
    assert (tag.pause_gestempelt, tag.netto) == (D("0.5"), D("8"))
    # Bestehende Buchung nachträglich mit Pause teilen
    Zeitbuchung.objects.all().delete()
    b = buchen(fest, "08:00", "16:00")
    bearbeiten = reverse("personal:zeit", args=[fest.pk, b.pk])
    admin_client.post(bearbeiten, {"datum": f"{TAG:%Y-%m-%d}", "kommen": "08:00",
                                   "pause_von": "11:00", "pause_bis": "11:45", "gehen": "16:00",
                                   "bemerkung": "Pause vergessen"})  # fmt: skip
    assert Zeitbuchung.objects.count() == 2
    b.refresh_from_db()
    assert timezone.localtime(b.ende).strftime("%H:%M") == "11:00"


def test_arbeitszeiterfassung_abschaltbar(fest, ehrenamt, client, anmelden, admin):
    """Die Tafel kann die Arbeitszeiterfassung ganz abschalten: Niemand stempelt mehr, der
    Menüpunkt verschwindet; erfasste Zeiten bleiben."""
    from django.urls import reverse

    einstellen(ehrenamtliche_stempeln=True)
    anmelden(client, fest)
    assert "Meine Arbeitszeit" in client.get(reverse("core:start")).content.decode()
    einstellen(aktiv=False)
    assert not arbeitszeit.darf_stempeln(fest) and not arbeitszeit.darf_stempeln(ehrenamt)
    assert "Meine Arbeitszeit" not in client.get(reverse("core:start")).content.decode()
    assert client.post(reverse("personal:stempeln"), {"aktion": "kommen"}).status_code in (403, 404)
    # Der Schalter steht in den Einstellungen und lässt sich wieder einschalten
    anmelden(client, admin)
    url = reverse("personal:arbeitszeit_einstellungen")
    assert "Arbeitszeiterfassung nutzen" in client.get(url).content.decode()
    client.post(url, {"aktiv": "on", "pausen_automatisch": "on", "offen_hoechstens_stunden": "14"})
    assert arbeitszeit.darf_stempeln(fest)


def test_arbeitszeiterfassung_je_person(fest, ehrenamt, client, anmelden, admin):
    """Die Angabe bei der Person geht der Einstellung der Tafel vor – in beide Richtungen. Wer
    nicht stempelt, bekommt kein Stundenkonto (es liefe sonst nur ins Minus)."""
    import datetime as dt

    from django.urls import reverse

    from apps.personal import berechnung
    from apps.personal.models import Arbeitsvertrag

    Arbeitsvertrag.objects.create(
        benutzer=fest, beginn=dt.date(2026, 1, 1), wochenstunden=40, urlaubstage=30
    )
    heute = dt.date(2026, 3, 31)
    assert berechnung.stundenkonto(fest, 2026, heute).saldo < 0  # Soll ohne gestempelte Zeit
    # Tafel schaltet ab: niemand stempelt, kein Minus mehr in der Liste
    einstellen(aktiv=False)
    konto = berechnung.stundenkonto(fest, 2026, heute)
    assert not konto.gefuehrt and konto.ohne_erfassung and konto.saldo == 0
    anmelden(client, admin)
    liste = client.get(reverse("personal:liste")).content.decode()
    assert "stempelt nicht" in liste and 'class="fehler"' not in liste
    # Für eine einzelne Person wieder einschalten
    url = reverse("personal:zeiterfassung", args=[ehrenamt.pk])
    assert client.post(url, {"zeiterfassung": "an"}).status_code == 302
    ehrenamt.refresh_from_db()
    assert arbeitszeit.darf_stempeln(ehrenamt) and not arbeitszeit.darf_stempeln(fest)
    # … und umgekehrt: Tafel an, eine Person ausgenommen
    einstellen(aktiv=True)
    client.post(reverse("personal:zeiterfassung", args=[fest.pk]), {"zeiterfassung": "aus"})
    fest.refresh_from_db()
    assert not arbeitszeit.darf_stempeln(fest)
    seite = client.get(reverse("personal:person", args=[fest.pk])).content.decode()
    assert "Arbeitszeit nicht erfasst wird" in seite
    client.post(reverse("personal:zeiterfassung", args=[fest.pk]), {"zeiterfassung": "unsinn"})
    fest.refresh_from_db()
    assert fest.zeiterfassung == "aus"  # ungültige Angabe ändert nichts


def test_auskunft_zeigt_pause(fest):
    """In der Auskunft steht bei einer mit „Pause“ beendeten Zeit „(Pause)“."""
    from apps.konten.auskunft import _gehen

    jetzt = timezone.now()
    b = Zeitbuchung(benutzer=fest, beginn=jetzt - dt.timedelta(hours=2), ende=jetzt, pause=True)
    assert _gehen(b).endswith(" (Pause)")
    b.pause = False
    assert "Pause" not in _gehen(b)
    b.ende = None
    assert _gehen(b) == "offen"
