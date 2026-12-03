import datetime as dt

import pytest
from django.urls import reverse

from apps.adressen.models import Adresse
from apps.core.models import TafelEinstellungen
from apps.konten import geburtstage, rollen

pytestmark = pytest.mark.django_db

GEB = reverse("konten:geburtstage")
START = reverse("core:start")


def mitarbeiter(django_user_model, nachname, geb, *, aktiv=True, stelle=False):
    konto = django_user_model.objects.create_user(
        username=nachname.lower(), last_name=nachname, is_active=aktiv
    )
    if stelle:
        from apps.kunden.models import Ausgabestelle

        konto.stelle = Ausgabestelle.objects.create(name=f"Stelle {nachname}")
        konto.save()
    Adresse.objects.create(art=Adresse.Art.PERSON, nachname=nachname, konto=konto, geburtsdatum=geb)
    return konto


def test_naechste_nur_aktive_mitarbeitende(django_user_model):
    heute = dt.date(2026, 3, 10)
    mitarbeiter(django_user_model, "Bald", dt.date(1980, 3, 15))  # in 5 Tagen
    mitarbeiter(django_user_model, "Spaet", dt.date(1990, 4, 20))  # außerhalb 14 Tage
    mitarbeiter(django_user_model, "Gesperrt", dt.date(1970, 3, 12), aktiv=False)
    mitarbeiter(django_user_model, "Tablet", dt.date(1975, 3, 11), stelle=True)
    # Person im Adressbuch ohne Konto zählt nicht als Mitarbeiter
    Adresse.objects.create(
        art=Adresse.Art.PERSON, nachname="Spender", geburtsdatum=dt.date(1960, 3, 13)
    )

    naechste = geburtstage.naechste(14, heute)
    assert [g["name"] for g in naechste] == ["Bald"]
    assert naechste[0]["wird"] == 46 and naechste[0]["in_tagen"] == 5


def test_naechste_heute_und_jahreswechsel(django_user_model):
    heute = dt.date(2026, 12, 28)
    mitarbeiter(django_user_model, "Heute", dt.date(1990, 12, 28))
    mitarbeiter(django_user_model, "Neujahr", dt.date(2000, 1, 2))  # im nächsten Jahr, in 5 Tagen
    naechste = geburtstage.naechste(14, heute)
    namen = [g["name"] for g in naechste]
    assert namen == ["Heute", "Neujahr"]
    assert naechste[0]["ist_heute"] and naechste[1]["in_tagen"] == 5
    assert naechste[1]["wird"] == 27  # Geburtstag 2027


def test_schalttag_wird_in_normaljahr_am_28_februar(django_user_model):
    heute = dt.date(2026, 2, 20)  # 2026 ist kein Schaltjahr
    mitarbeiter(django_user_model, "Schalt", dt.date(2000, 2, 29))
    naechste = geburtstage.naechste(14, heute)
    assert naechste and naechste[0]["naechster"] == dt.date(2026, 2, 28)


def test_kalender_nach_monaten(django_user_model):
    heute = dt.date(2026, 5, 1)
    mitarbeiter(django_user_model, "Maerz", dt.date(1980, 3, 15))
    mitarbeiter(django_user_model, "MaerzFrueh", dt.date(1985, 3, 2))
    kal = geburtstage.kalender(heute)
    maerz = kal[2]
    assert maerz["name"] == "März"
    assert [e["name"] for e in maerz["eintraege"]] == ["MaerzFrueh", "Maerz"]  # nach Tag sortiert


def test_seite_braucht_recht(admin_client, client, anmelden, benutzer_mit_rolle, django_user_model):
    mitarbeiter(django_user_model, "Heute", _heute_geb())
    # Admin (alle Rechte) sieht die Seite samt Name
    inhalt = admin_client.get(GEB).content.decode()
    assert "Geburtstage des Teams" in inhalt and "Heute" in inhalt
    # Rolle ohne das Recht: kein Zugriff
    anmelden(client, benutzer_mit_rolle("aus", rollen.AUSGABESTELLE))
    assert client.get(GEB).status_code == 403


def test_startseite_kachel_nur_mit_einstellung(admin_client, django_user_model):
    mitarbeiter(django_user_model, "Heute", _heute_geb())
    # Vorgabe aus → keine Kachel
    assert "Nächste Geburtstage" not in admin_client.get(START).content.decode()
    t = TafelEinstellungen.laden()
    t.geburtstage_startseite = True
    t.save()
    inhalt = admin_client.get(START).content.decode()
    assert "Nächste Geburtstage" in inhalt and "Heute" in inhalt


def _heute_geb() -> dt.date:
    from django.utils import timezone

    heute = timezone.localdate()
    # ein Geburtstag „heute", aber in einem früheren Jahr (29.02. gibt es 1980)
    return dt.date(1980, heute.month, heute.day)


def test_letzte_sieben_tage(django_user_model, admin_client):
    heute = dt.date(2026, 1, 3)
    mitarbeiter(django_user_model, "Gestern", dt.date(1980, 1, 2))
    mitarbeiter(django_user_model, "Silvester", dt.date(1990, 12, 31))  # über den Jahreswechsel
    mitarbeiter(django_user_model, "Heute", dt.date(1985, 1, 3))  # heute zählt zu „nächste"
    mitarbeiter(django_user_model, "Zulange", dt.date(1970, 12, 20))  # 14 Tage her
    letzte = geburtstage.letzte(7, heute)
    assert [g["name"] for g in letzte] == ["Gestern", "Silvester"]
    assert letzte[0]["vor_tagen"] == 1 and letzte[0]["wurde"] == 46
    assert letzte[1]["vor_tagen"] == 3 and letzte[1]["wurde"] == 35


# --- Geburtstagsbrief auf der Startseite (ADR 0170) ---------------------------------------------

GESEHEN = reverse("konten:geburtstagsbrief_gesehen")


def _geb(tage_her=0, jahr=1980) -> dt.date:
    """Ein Geburtsdatum, dessen Geburtstag vor ``tage_her`` Tagen war (0 = heute)."""
    from django.utils import timezone

    tag = timezone.localdate() - dt.timedelta(days=tage_her)
    return dt.date(jahr, tag.month, tag.day)


def _person(django_user_model, vorname, nachname, geb, rolle=None):
    konto = mitarbeiter(django_user_model, nachname, geb)
    Adresse.objects.filter(konto=konto).update(vorname=vorname)
    if rolle:
        from django.contrib.auth.models import Group

        konto.groups.add(Group.objects.get(name=rolle))
    return konto


def test_eigener_brief_heute_und_danke(client, anmelden, django_user_model, admin):
    from django.utils import timezone

    from apps.konten.models import GeburtstagGruss

    heute = timezone.localdate()
    if (heute.month, heute.day) == (2, 29):
        pytest.skip("am Schalttag gibt es 1980 den 29.02., der Test rechnet mit festen Jahren")
    ich = _person(django_user_model, "Erika", "Probe", _geb(), "Verteilung")
    _person(django_user_model, "Otto", "Kollege", _geb())  # hat auch heute, geht mich nichts an
    anmelden(client, ich)
    seite = client.get(START).content.decode()
    assert 'template class="geburtstagsbrief"' in seite and "js/geburtstagsbrief.js" in seite
    assert "Alles Gute zum Geburtstag, Erika!" in seite and "Nachträglich" not in seite
    assert "Kollege" not in seite and ">Danke!<" in seite and "wird " not in seite
    ich_adresse = Adresse.objects.get(konto=ich)
    assert f'value="{ich_adresse.pk}:{heute:%Y-%m-%d}"' in seite
    # nur POST; „Danke!“ merkt es, danach kommt der Brief nicht wieder
    assert client.get(GESEHEN).status_code == 405
    antwort = client.post(GESEHEN, {"gruss": f"{ich_adresse.pk}:{heute:%Y-%m-%d}"})
    assert antwort.url == START
    assert GeburtstagGruss.objects.get().benutzer == ich
    assert "geburtstagsbrief" not in client.get(START).content.decode()


def test_eigener_brief_gestern(client, anmelden, django_user_model, admin):
    ich = _person(django_user_model, "Erika", "Probe", _geb(1), "Verteilung")
    anmelden(client, ich)
    seite = client.get(START).content.decode()
    assert "Nachträglich alles Gute zum Geburtstag, Erika!" in seite
    # vorgestern ist vorbei
    Adresse.objects.filter(konto=ich).update(geburtsdatum=_geb(2))
    assert "geburtstagsbrief" not in client.get(START).content.decode()


def test_brief_zu_allen_nur_mit_recht(client, anmelden, django_user_model, recht_geben, admin):
    from django.utils import timezone

    from apps.konten.models import GeburtstagGruss

    heute = timezone.localdate()
    _person(django_user_model, "Otto", "Heutig", _geb(0, 1976))
    _person(django_user_model, "Paula", "Gestrig", _geb(1, 1990))
    _person(django_user_model, "Karl", "Frueher", _geb(3))
    mitarbeiter(django_user_model, "Gesperrt", _geb(), aktiv=False)
    mitarbeiter(django_user_model, "Stellenkonto", _geb(), stelle=True)
    vorstand = _person(django_user_model, "Vera", "Vorstand", _geb(100), "Büro")
    anmelden(client, vorstand)
    # ohne das Recht: nichts
    assert "geburtstagsbrief" not in client.get(START).content.decode()
    assert geburtstage.brief(vorstand, heute) == []
    recht_geben("Büro", "mitarbeitende.geburtstagsbrief")
    seite = client.get(START).content.decode()
    assert "Geburtstag im Team" in seite and ">Gratuliert<" in seite
    assert f"Heute hat <strong>Otto Heutig</strong> Geburtstag (wird {heute.year - 1976})" in seite
    gestern = heute - dt.timedelta(days=1)
    assert (
        f"Gestern hatte <strong>Paula Gestrig</strong> Geburtstag (wurde {gestern.year - 1990})"
        in seite
    )
    assert seite.index("Otto Heutig") < seite.index("Paula Gestrig")  # heute vor gestern
    # vor drei Tagen, gesperrt, Konto einer Ausgabestelle: nicht dabei
    vorstand = django_user_model.objects.get(pk=vorstand.pk)  # Rechte frisch laden
    assert [e["name"] for e in geburtstage.brief(vorstand, heute)] == [
        "Otto Heutig",
        "Paula Gestrig",
    ]
    assert "Karl Frueher" not in seite
    # „Gratuliert“ nur für Otto: Paula bleibt stehen
    otto = Adresse.objects.get(nachname="Heutig")
    client.post(GESEHEN, {"gruss": [f"{otto.pk}:{heute:%Y-%m-%d}", "quatsch", "7:kein-datum"]})
    seite = client.get(START).content.decode()
    assert "Otto Heutig" not in seite and "Paula Gestrig" in seite
    # Fremdes lässt sich nicht merken: Karl steht mir nicht als Brief zu
    karl = Adresse.objects.get(nachname="Frueher")
    client.post(GESEHEN, {"gruss": f"{karl.pk}:{heute:%Y-%m-%d}"})
    assert GeburtstagGruss.objects.count() == 1
    # ein anderes Konto mit dem Recht sieht Otto weiter – gemerkt wird je Konto
    zweite = _person(django_user_model, "Zora", "Zweite", _geb(50), "Büro")
    assert [e["name"] for e in geburtstage.brief(zweite, heute)] == ["Otto Heutig", "Paula Gestrig"]


def test_eigener_und_andere_in_einem_brief(admin, admin_client, django_user_model):
    """Admin hat alle Rechte: eigener Glückwunsch vorn, die anderen darunter."""
    Adresse.objects.create(
        art=Adresse.Art.PERSON, vorname="Anna", nachname="Admin", konto=admin, geburtsdatum=_geb()
    )
    _person(django_user_model, "Otto", "Heutig", _geb())
    seite = admin_client.get(START).content.decode()
    assert "Alles Gute zum Geburtstag, Anna!" in seite and "Otto Heutig" in seite
    assert "Anna Admin</strong>" not in seite and "Danke – und gratuliert" in seite


def test_schalter_aus_und_frist(admin_client, django_user_model, admin):
    from django.utils import timezone

    from apps.konten.models import GeburtstagGruss

    _person(django_user_model, "Otto", "Heutig", _geb())
    assert "geburtstagsbrief" in admin_client.get(START).content.decode()
    t = TafelEinstellungen.laden()
    assert t.geburtstagsbrief  # Vorgabe an
    t.geburtstagsbrief = False
    t.save()
    assert "geburtstagsbrief" not in admin_client.get(START).content.decode()
    # Merker verschwinden nach 30 Tagen
    heute = timezone.localdate()
    otto = Adresse.objects.get(nachname="Heutig")
    for alt in (31, 30):
        GeburtstagGruss.objects.create(
            benutzer=admin, adresse=otto, tag=heute - dt.timedelta(days=alt)
        )
    assert geburtstage.fristen_anwenden(heute) == 1
    assert GeburtstagGruss.objects.get().tag == heute - dt.timedelta(days=30)


def test_schalttag_im_brief(django_user_model, admin):
    """29.02. wird in einem Jahr ohne Schalttag am 28.02. gefeiert – auch im Brief."""
    _person(django_user_model, "Lea", "Schalt", dt.date(1988, 2, 29))
    assert [e["gestern"] for e in geburtstage.brief(admin, dt.date(2026, 2, 28))] == [False]
    assert [e["gestern"] for e in geburtstage.brief(admin, dt.date(2026, 3, 1))] == [True]
    assert geburtstage.brief(admin, dt.date(2026, 3, 2)) == []
    assert [e["alter"] for e in geburtstage.brief(admin, dt.date(2028, 2, 29))] == [40]
    # Jahreswechsel: Silvester ist am 1.1. „gestern“
    _person(django_user_model, "Sil", "Vester", dt.date(1990, 12, 31))
    (eintrag,) = geburtstage.brief(admin, dt.date(2027, 1, 1))
    assert (eintrag["name"], eintrag["gestern"], eintrag["alter"]) == ("Sil Vester", True, 36)


# --- Glückwunsch-Mail zum Geburtstag (ADR 0178) -------------------------------------------------


@pytest.fixture
def mailserver(db):
    from apps.core import geheimnis
    from apps.core.models import MailEinstellungen

    m = MailEinstellungen.laden()
    m.server, m.port, m.benutzer, m.absender = "mail.example.org", 587, "tafel", "t@example.org"
    m.passwort_verschluesselt = geheimnis.verschluesseln("erfunden")
    m.save()
    return m


def _vorlagen():
    from apps.serienbriefe.models import GEBURTSTAG, GEBURTSTAG_NACH, Vorlage

    Vorlage.objects.create(
        name="Geburtstag", betreff="Alles Gute, {vorname}!", verwendung=GEBURTSTAG,
        text="<p>{anrede_du}</p><p>herzlichen Glückwunsch zum {alter}. Geburtstag!</p>",
    )  # fmt: skip
    Vorlage.objects.create(
        name="Geburtstag nachträglich", betreff="Nachträglich alles Gute, {vorname}!",
        verwendung=GEBURTSTAG_NACH, text="<p>{anrede_du}</p><p>nachträglich alles Gute!</p>",
    )  # fmt: skip


def _mail_adresse(pk, tag, von=""):
    return reverse("konten:geburtstagsmail", args=[pk, f"{tag:%Y-%m-%d}"]) + von


def test_geburtstagsmail_ansehen_aendern_senden(admin, admin_client, django_user_model, mailserver):
    from django.core import mail as postfach
    from django.utils import timezone

    from apps.konten.models import GeburtstagGruss, GeburtstagMail
    from apps.serienbriefe.models import Versand, Vorlage

    heute = timezone.localdate()
    _person(django_user_model, "Otto", "Heutig", _geb(0, 1976))
    otto = Adresse.objects.get(nachname="Heutig")
    Adresse.objects.filter(pk=otto.pk).update(email="otto@example.org", anrede="Herr")
    # ohne gekennzeichnete Vorlage: kein Knopf, die Seite verweist auf die Serienbriefe
    assert "Glückwunsch per E-Mail" not in admin_client.get(START).content.decode()
    antwort = admin_client.get(_mail_adresse(otto.pk, heute), follow=True)
    assert "Verwendung" in antwort.content.decode()
    _vorlagen()
    adresse = _mail_adresse(otto.pk, heute)
    start = admin_client.get(START).content.decode()
    assert adresse in start and "Glückwunsch per E-Mail" in start
    # die Seite zeigt die fertige Mail zum Ändern – noch ist nichts gesendet
    seite = admin_client.get(adresse).content.decode()
    assert "otto@example.org" in seite and "Alles Gute, Otto!" in seite
    assert f"herzlichen Glückwunsch zum {heute.year - 1976}. Geburtstag" in seite
    assert "Lieber Otto," in seite and ">Abbrechen<" in seite
    assert not postfach.outbox and not GeburtstagMail.objects.exists()
    # leerer Text wird nicht gesendet
    leer = admin_client.post(adresse, {"betreff": "Alles Gute", "text": ""})
    assert "Bitte Betreff und Text" in leer.content.decode() and not postfach.outbox
    # geänderter Text geht hinaus, die Vorlage bleibt
    antwort = admin_client.post(adresse, {
        "betreff": "Alles Gute, lieber Otto!",
        "text": "<p>Lieber Otto,</p><p>bleib gesund – das ganze Team gratuliert!</p>",
    })  # fmt: skip
    assert antwort.status_code == 302 and antwort["Location"] == START
    (gesendet,) = postfach.outbox
    assert gesendet.to == ["otto@example.org"] and gesendet.subject == "Alles Gute, lieber Otto!"
    assert "das ganze Team gratuliert" in gesendet.body
    assert "herzlichen Glückwunsch" in Vorlage.objects.get(name="Geburtstag").text
    v = Versand.objects.get()
    assert v.empfaenger == [f"a:{otto.pk}"] and v.vorlage == "Geburtstag" and v.anzahl == 1
    # gilt für mich als gratuliert; andere mit dem Recht sehen, dass schon geschrieben wurde
    assert GeburtstagGruss.objects.filter(benutzer=admin, adresse=otto, tag=heute).exists()
    assert "Heute hat" not in admin_client.get(START).content.decode()
    kalender = admin_client.get(GEB).content.decode()
    assert "Mail gesendet am" in kalender
    assert "schon gesendet" in admin_client.get(adresse).content.decode()


def test_geburtstagsmail_nachtraeglich_ohne_adresse_und_grenzen(
    admin, admin_client, django_user_model, mailserver
):
    from django.core import mail as postfach
    from django.utils import timezone

    heute = timezone.localdate()
    _vorlagen()
    _person(django_user_model, "Paula", "Gestrig", _geb(3, 1990))
    _person(django_user_model, "Karl", "Ohnemail", _geb(0))
    _person(django_user_model, "Lena", "Lange", _geb(9))
    paula = Adresse.objects.get(nachname="Gestrig")
    Adresse.objects.filter(pk=paula.pk).update(email="paula@example.org")
    karl, lena = Adresse.objects.get(nachname="Ohnemail"), Adresse.objects.get(nachname="Lange")
    vor3 = heute - dt.timedelta(days=3)
    # im Kalender bei den letzten 7 Tagen, mit Rückweg in den Kalender
    kalender = admin_client.get(GEB).content.decode()
    adresse = _mail_adresse(paula.pk, vor3, "?von=kalender")
    assert adresse in kalender and "keine E-Mail-Adresse" in kalender
    seite = admin_client.get(adresse).content.decode()
    assert "Nachträglich alles Gute, Paula!" in seite and "nachträglich alles Gute!" in seite
    antwort = admin_client.post(adresse, {"betreff": "Nachträglich", "text": "<p>Alles Gute!</p>"})
    assert antwort["Location"] == GEB and len(postfach.outbox) == 1
    # ohne E-Mail-Adresse: kein Knopf im Brief, Senden gesperrt
    start = admin_client.get(START).content.decode()
    assert "keine E-Mail-Adresse hinterlegt" in start
    assert _mail_adresse(karl.pk, heute) not in start
    ohne = admin_client.post(_mail_adresse(karl.pk, heute), {"betreff": "x", "text": "<p>x</p>"})
    assert "keine E-Mail-Adresse" in ohne.content.decode() and len(postfach.outbox) == 1
    # falscher Tag, zu lange her, kaputtes Datum: nichts
    assert admin_client.get(_mail_adresse(paula.pk, heute)).status_code == 404
    vor9 = heute - dt.timedelta(days=9)
    assert admin_client.get(_mail_adresse(lena.pk, vor9)).status_code == 404
    assert admin_client.get(f"/konten/geburtstage/mail/{paula.pk}/quatsch/").status_code == 404


def test_geburtstagsmail_nur_mit_beiden_rechten(
    client, anmelden, django_user_model, recht_geben, admin, mailserver
):
    from django.utils import timezone

    heute = timezone.localdate()
    _vorlagen()
    _person(django_user_model, "Otto", "Heutig", _geb(0))
    otto = Adresse.objects.get(nachname="Heutig")
    Adresse.objects.filter(pk=otto.pk).update(email="otto@example.org")
    vera = _person(django_user_model, "Vera", "Vorstand", _geb(100), "Verteilung")
    anmelden(client, vera)
    adresse = _mail_adresse(otto.pk, heute)
    assert client.get(adresse).status_code == 403
    recht_geben("Verteilung", "mitarbeitende.geburtstagsbrief")
    assert client.get(adresse).status_code == 403
    start = client.get(START).content.decode()
    assert "Otto Heutig" in start and "Glückwunsch per E-Mail" not in start
    recht_geben("Verteilung", "serienbriefe.erstellen")
    assert client.get(adresse).status_code == 200
    assert "Glückwunsch per E-Mail" in client.get(START).content.decode()
    # sich selbst schreibt niemand
    ich = Adresse.objects.get(konto=vera)
    Adresse.objects.filter(pk=ich.pk).update(geburtsdatum=_geb(0), email="vera@example.org")
    assert client.get(_mail_adresse(ich.pk, heute)).status_code == 404


def test_je_verwendung_nur_eine_vorlage(db):
    from apps.konten import geburtstagsmail
    from apps.serienbriefe.models import GEBURTSTAG, Vorlage

    assert geburtstagsmail.vorlage() is None
    alt = Vorlage.objects.create(name="Alt", betreff="a", text="<p>a</p>", verwendung=GEBURTSTAG)
    neu = Vorlage.objects.create(name="Neu", betreff="n", text="<p>n</p>", verwendung=GEBURTSTAG)
    alt.refresh_from_db()
    assert alt.verwendung == "" and geburtstagsmail.vorlage() == neu
    # ohne eigene Vorlage „nachträglich“ gilt die erste
    assert geburtstagsmail.vorlage(nachtraeglich=True) == neu


# --- Glückwunsch vormerken: der Server schickt am Geburtstag (ADR 0179) --------------------------


def _in(tage, jahr=1980) -> dt.date:
    """Ein Geburtsdatum, dessen Geburtstag in ``tage`` Tagen ist."""
    from django.utils import timezone

    tag = timezone.localdate() + dt.timedelta(days=tage)
    return dt.date(jahr, tag.month, 28 if (tag.month, tag.day) == (2, 29) else tag.day)


def _zeitpunkt(tag, stunde, minute=0):
    from django.utils import timezone

    return timezone.make_aware(dt.datetime.combine(tag, dt.time(stunde, minute)))


def test_glueckwunsch_vormerken_aendern_und_server_sendet(
    admin, admin_client, django_user_model, mailserver
):
    from django.core import mail as postfach
    from django.utils import timezone

    from apps.konten import geburtstagsmail
    from apps.konten.models import GeburtstagMail, GeburtstagVormerkung

    django_user_model.objects.filter(pk=admin.pk).update(email="chef@example.org")
    heute = timezone.localdate()
    _vorlagen()
    _person(django_user_model, "Otto", "Bald", _in(5, 1976))
    otto = Adresse.objects.get(nachname="Bald")
    Adresse.objects.filter(pk=otto.pk).update(email="otto@example.org", anrede="Herr")
    tag = heute + dt.timedelta(days=5)
    adresse = _mail_adresse(otto.pk, tag)
    kalender = admin_client.get(GEB).content.decode()
    assert adresse in kalender and "Glückwunsch vorbereiten" in kalender
    seite = admin_client.get(adresse).content.decode()
    assert "Am Geburtstag senden" in seite and 'name="uhrzeit"' in seite and "08:00" in seite
    assert f"zum {tag.year - 1976}. Geburtstag" in seite  # nicht die nachträgliche Vorlage
    # vormerken: nichts geht hinaus
    antwort = admin_client.post(adresse, {
        "betreff": "Alles Gute, Otto!", "text": "<p>Lieber Otto, alles Gute!</p>",
        "uhrzeit": "07:30",
    })  # fmt: skip
    assert antwort["Location"] == GEB and not postfach.outbox
    m = GeburtstagVormerkung.objects.get()
    assert (m.tag, m.uhrzeit, m.von) == (tag, dt.time(7, 30), admin)
    kalender = admin_client.get(GEB).content.decode()
    assert "vorgemerkt für" in kalender and "07:30 Uhr" in kalender
    # ändern: Text und Uhrzeit, die zuletzt gewählte Uhrzeit ist der nächste Vorschlag
    seite = admin_client.get(adresse).content.decode()
    assert "Änderung speichern" in seite and "Vormerkung löschen" in seite and "07:30" in seite
    admin_client.post(adresse, {
        "betreff": "Alles Gute, Otto!", "text": "<p>Lieber Otto, bleib gesund!</p>",
        "uhrzeit": "09:15",
    })  # fmt: skip
    m = GeburtstagVormerkung.objects.get()
    assert m.uhrzeit == dt.time(9, 15) and "bleib gesund" in m.text
    assert geburtstagsmail.uhrzeit_vorschlag(admin) == dt.time(9, 15)
    # vor dem Tag und vor der Uhrzeit sendet der Server nichts
    assert geburtstagsmail.faellige_senden(_zeitpunkt(tag - dt.timedelta(days=1), 12)) == 0
    assert geburtstagsmail.faellige_senden(_zeitpunkt(tag, 9, 10)) == 0
    assert not postfach.outbox
    # zur Uhrzeit: Mail ans Geburtstagskind, Meldung an die Person, die vorgemerkt hat
    assert geburtstagsmail.faellige_senden(_zeitpunkt(tag, 9, 15)) == 1
    an_otto, meldung = postfach.outbox
    assert an_otto.to == ["otto@example.org"] and "bleib gesund" in an_otto.body
    assert meldung.to == ["chef@example.org"] and "Otto Bald" in meldung.subject
    assert "gesendet" in meldung.subject
    assert not GeburtstagVormerkung.objects.exists()
    assert GeburtstagMail.objects.get().von
    # ein zweiter Lauf sendet nicht noch einmal
    assert geburtstagsmail.faellige_senden(_zeitpunkt(tag, 9, 20)) == 0
    assert len(postfach.outbox) == 2


def test_vormerkung_loeschen_grenzen_und_jahreskalender(
    admin, admin_client, django_user_model, mailserver
):
    from django.utils import timezone

    from apps.core.models import PapierkorbEintrag
    from apps.konten.models import GeburtstagVormerkung

    heute = timezone.localdate()
    _vorlagen()
    _person(django_user_model, "Paula", "Spaeter", _in(100))
    paula = Adresse.objects.get(nachname="Spaeter")
    Adresse.objects.filter(pk=paula.pk).update(email="paula@example.org")
    tag = heute + dt.timedelta(days=100)
    adresse = _mail_adresse(paula.pk, tag)
    # nicht in den nächsten 14 Tagen, aber im Jahreskalender mit kleinem Link
    kalender = admin_client.get(GEB).content.decode()
    assert adresse in kalender and "✉ vorbereiten" in kalender
    daten = {"betreff": "Alles Gute!", "text": "<p>Alles Gute!</p>", "uhrzeit": "08:00"}
    assert "Uhrzeit" in admin_client.post(adresse, daten | {"uhrzeit": "25:99"}).content.decode()
    assert not GeburtstagVormerkung.objects.exists()
    admin_client.post(adresse, daten)
    assert GeburtstagVormerkung.objects.count() == 1
    admin_client.post(adresse, {"aktion": "loeschen"})
    assert not GeburtstagVormerkung.objects.exists() and PapierkorbEintrag.objects.count() == 1
    # falscher Tag und mehr als ein Jahr voraus: nichts
    assert admin_client.get(_mail_adresse(paula.pk, tag + dt.timedelta(days=1))).status_code == 404
    weit = dt.date(tag.year + 1, tag.month, tag.day)
    assert admin_client.get(_mail_adresse(paula.pk, weit)).status_code == 404


def test_vorgemerkt_aber_versand_scheitert(admin, admin_client, django_user_model, mailserver):
    from django.core import mail as postfach
    from django.utils import timezone

    from apps.konten import geburtstagsmail
    from apps.konten.models import GeburtstagVormerkung

    django_user_model.objects.filter(pk=admin.pk).update(email="chef@example.org")
    admin.refresh_from_db()
    heute = timezone.localdate()
    _vorlagen()
    konto = _person(django_user_model, "Karl", "Weg", _geb(0))
    karl = Adresse.objects.get(nachname="Weg")
    Adresse.objects.filter(pk=karl.pk).update(email="karl@example.org")
    karl.refresh_from_db()
    from apps.serienbriefe.models import Vorlage

    v = Vorlage.objects.get(name="Geburtstag")
    geburtstagsmail.vormerken(admin, karl, heute, dt.time(8, 0), v, "Alles Gute", "<p>Hallo</p>")
    # die Adresse wurde inzwischen gelöscht: nicht senden, Fehler merken, weiter vorgemerkt
    Adresse.objects.filter(pk=karl.pk).update(email="")
    assert geburtstagsmail.faellige_senden(_zeitpunkt(heute, 8, 5)) == 0
    m = GeburtstagVormerkung.objects.get()
    assert "keine E-Mail-Adresse" in m.fehler and not postfach.outbox
    # Adresse nachgetragen: der nächste Lauf am selben Tag schickt
    Adresse.objects.filter(pk=karl.pk).update(email="karl@example.org")
    assert geburtstagsmail.faellige_senden(_zeitpunkt(heute, 8, 10)) == 1
    postfach.outbox.clear()
    # gesperrtes Konto bis zum Tagesende: am Tag danach einmal die Meldung, Vormerkung bleibt
    geburtstagsmail.vormerken(admin, karl, heute, dt.time(8, 0), v, "Alles Gute", "<p>Hallo</p>")
    django_user_model.objects.filter(pk=konto.pk).update(is_active=False)
    assert geburtstagsmail.faellige_senden(_zeitpunkt(heute, 23, 55)) == 0
    morgen = heute + dt.timedelta(days=1)
    assert geburtstagsmail.faellige_senden(_zeitpunkt(morgen, 0, 5)) == 0
    (meldung,) = postfach.outbox
    assert meldung.to == ["chef@example.org"] and "nicht gesendet" in meldung.subject
    assert geburtstagsmail.faellige_senden(_zeitpunkt(morgen, 0, 10)) == 0
    assert len(postfach.outbox) == 1 and GeburtstagVormerkung.objects.count() == 1


def test_befehl_schickt_vorgemerkte(db, monkeypatch):
    from django.core.management import call_command

    from apps.konten import geburtstagsmail

    gerufen = []
    monkeypatch.setattr(geburtstagsmail, "faellige_senden", lambda: gerufen.append(1) or 0)
    call_command("benachrichtigungen_senden")
    assert gerufen == [1]


def test_geburtstagsmail_zeigt_unterschrift_der_vorlage(
    admin, admin_client, django_user_model, mailserver, settings, tmp_path
):
    """Frei gesetzte Grafiken der Vorlage (Unterschrift) hängen beim Senden unter dem Text – die
    Seite zeigt sie deshalb schon vorher."""
    from django.core import mail as postfach
    from django.utils import timezone

    from apps.serienbriefe import grafiken
    from apps.serienbriefe.models import GEBURTSTAG, Vorlage
    from tests.test_serienbriefe_frei import _unterschrift

    settings.MEDIA_ROOT = tmp_path
    heute = timezone.localdate()
    _vorlagen()
    _person(django_user_model, "Otto", "Heutig", _geb(0))
    otto = Adresse.objects.get(nachname="Heutig")
    Adresse.objects.filter(pk=otto.pk).update(email="otto@example.org")
    adresse = _mail_adresse(otto.pk, heute)
    assert 'id="gm-grafiken"' not in admin_client.get(adresse).content.decode()
    g = grafiken.speichern(_unterschrift(), freistellen=True)
    Vorlage.objects.filter(verwendung=GEBURTSTAG).update(
        freie_grafiken=[{"grafik": g.pk, "x": 30, "y": 230, "breite": 40, "seite": "letzte"}]
    )
    seite = admin_client.get(adresse).content.decode()
    assert 'id="gm-grafiken"' in seite and grafiken.adresse(g) in seite
    # „Vorschau“: die ganze Mail mit geändertem Text, Unterschrift und Fußzeile – nichts geht hinaus
    Vorlage.objects.filter(verwendung=GEBURTSTAG).update(fusszeile="<p>Tafel Musterstadt e. V.</p>")
    assert 'id="gm-vorschau"' not in seite
    vorschau = admin_client.post(adresse, {
        "betreff": "Alles Gute, Otto", "text": "<p>Bleib gesund!</p>", "aktion": "vorschau",
    }).content.decode()  # fmt: skip
    teil = vorschau[vorschau.index('id="gm-vorschau"') :]
    assert "Alles Gute, Otto" in teil and "Bleib gesund!" in teil and "otto@example.org" in teil
    assert grafiken.adresse(g) in teil and "Tafel Musterstadt e. V." in teil
    assert (
        "Bleib gesund!" in vorschau[: vorschau.index('id="gm-vorschau"')]
    )  # Text bleibt im Editor
    assert not postfach.outbox
    admin_client.post(adresse, {"betreff": "Alles Gute", "text": "<p>Alles Gute!</p>"})
    (gesendet,) = postfach.outbox
    assert "cid:" in gesendet.alternatives[0][0]  # die Unterschrift steckt in der Mail
