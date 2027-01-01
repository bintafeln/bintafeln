"""Öffentliche Demo: setzt die Installation auf erfundene Beispieldaten zurück (ADR 0022).

Nur mit BINTAFELN_DEMO=true. Alle Daten der Installation werden dabei gelöscht.
"""

import datetime as dt
import shutil
from decimal import Decimal
from importlib import import_module
from pathlib import Path

from auditlog.context import disable_auditlog
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.db import transaction
from django.utils import timezone

from apps.core import demo_daten
from apps.core.models import TafelEinstellungen
from apps.konten import rollen
from apps.konten.models import DokumentKategorie, Rolle, Stammdaten
from apps.kunden import importieren, merkmale
from apps.kunden.models import Dokumentart
from apps.personal.models import Arbeitsvertrag, Zeitbuchung

BEISPIELE = Path(settings.BASE_DIR) / "docs" / "beispiele" / "import"

# Benutzername, Vorname, Nachname, Rollen, fest angestellt – alles erfunden.
KONTEN = [
    ("demo-admin", "Ada", "Admin", [rollen.ADMIN], False),
    ("demo-buero", "Berta", "Büro", [rollen.BUERO], False),
    ("demo-ausgabe", "Anton", "Ausgabe", [rollen.AUSGABESTELLE, rollen.VERTEILUNG], False),
    ("demo-personal", "Paula", "Personal", [rollen.PERSONAL], False),
    ("demo-fest", "Frieda", "Fest", [rollen.AUSGABESTELLE, rollen.VERTEILUNG, rollen.FAHRER], True),
]


# Anfänge der Benutzernamen, die die Demo selbst anlegt (auch die Beispielpläne der Module)
DEMO_KONTEN = ("demo-", "beispiel-fd-", "beispiel-dp-")


def fremde_konten() -> list[str]:
    """Konten, die nicht von der Demo stammen: Hinweis auf eine echte Installation.

    Konten von Ausgabestellen (ADR 0059) zählen nicht: Demo-Besucher dürfen welche anlegen.
    """
    konten = get_user_model().objects.filter(stelle__isnull=True)
    for anfang in DEMO_KONTEN:
        konten = konten.exclude(username__startswith=anfang)
    return list(konten.order_by("username").values_list("username", flat=True)[:3])


def zuruecksetzen(heute: dt.date | None = None, erzwingen: bool = False) -> None:
    if not settings.DEMO:
        raise ImproperlyConfigured("Nur im Demo-Betrieb (BINTAFELN_DEMO=true) erlaubt.")
    if not settings.DEMO_PASSWORT:
        raise ImproperlyConfigured("BINTAFELN_DEMO_PASSWORT fehlt in .env.")
    fremde = fremde_konten()
    if fremde and not erzwingen:
        raise ImproperlyConfigured(
            f"Abbruch: Diese Datenbank enthält Konten, die nicht aus der Demo stammen "
            f"({', '.join(fremde)}). Das sieht nach einer echten Installation aus; es wurde "
            "nichts gelöscht. Bitte prüfen, ob der Befehl im richtigen Ordner läuft."
        )
    heute = heute or timezone.localdate()
    call_command("flush", interactive=False, verbosity=0)
    _medien_leeren()
    anlegen(heute)


def anlegen(heute: dt.date) -> None:
    """Legt die erfundenen Demo-Daten in einer leeren Datenbank an (ohne vorher zu löschen)."""
    with transaction.atomic(), disable_auditlog():
        _grundlagen()
        konten = _konten()
        _kunden(konten["demo-admin"], heute)
        _arbeitszeit(konten["demo-fest"], heute)
        _module()
        _fuellen(konten, heute)


# Module, die die Demo einschaltet; das Wetter nicht (braucht Internet und einen echten Ort).
DEMO_MODULE = ["aufruf", "warteliste", "wochenuebersicht", "links", "abrechnung", "listen",
               "fahrdienst", "dienstplan", "tickets", "touren", "einladungen"]  # fmt: skip
TABLET = "demo-tablet"


def _module() -> None:
    """Module einschalten und mit Beispielen füllen: Links, Selbstabholer, Konto einer
    Ausgabestelle (Anmeldung mit deren Namen und dem Demo-Passwort)."""
    from apps.core import module
    from apps.kunden.models import Ausgabestelle
    from apps.links.models import Link, LinkGruppe
    from apps.wochenuebersicht.models import Selbstabholer

    vorhanden = {m.kennung for m in module.alle()}
    e = TafelEinstellungen.laden()
    e.module = [k for k in DEMO_MODULE if k in vorhanden]
    e.save()
    anzeigen = LinkGruppe.objects.create(titel="Anzeigen und Listen", reihenfolge=1)
    technik = LinkGruppe.objects.create(titel="Technik", reihenfolge=2)
    for titel, untertitel, beschreibung, adresse, symbol, gruppe, mehr in [
        ("Kundennummernanzeige", "Aufruf", "Monitor, Handy-Steuerung und Kiosk", "/aufruf/", "🖥️",
         anzeigen, {"neuer_tab": True}),
        ("Wochenübersicht", "Soll und Ist", "Ausgabestellen je Wochentag mit Druck",
         "/wochenuebersicht/", "📊", anzeigen, {"neuer_tab": False}),
        ("Webseite der Tafel", "Beispiel", "Hier steht der Link zur eigenen Webseite",
         "https://example.org", "🌐", None, {}),
        ("Serververwaltung", "Beispiel", "Nur für Admins sichtbar", "https://example.org/server",
         "🛠️", technik, {"warnung": "Nur für Admins – Änderungen wirken sofort"}),
    ]:  # fmt: skip
        link = Link.objects.create(titel=titel, untertitel=untertitel,
                                   beschreibung=beschreibung, adresse=adresse, symbol=symbol,
                                   gruppe=gruppe, **mehr)  # fmt: skip
        if gruppe == technik:  # nur für die Rolle Admin sichtbar
            link.rollen.add(Group.objects.get_or_create(name=rollen.ADMIN)[0])
    frauenhaus = Selbstabholer.objects.create(name="Frauenhaus (Beispiel)", tage="Mo, Mi",
                                              personen=12, ort="Musterstadt")  # fmt: skip
    frauenhaus.kontakte.create(name="Erika Beispiel", funktion="Leitung",
                               telefon="0000 000000", email="leitung@example.org")  # fmt: skip
    Selbstabholer.objects.create(name="Jugendtreff (Beispiel)", tage="Fr", personen=25)
    stelle = Ausgabestelle.objects.order_by("name").first()
    if stelle:
        tablet = get_user_model().objects.create_user(
            username=TABLET, password=settings.DEMO_PASSWORT, first_name=stelle.name, stelle=stelle,
        )  # fmt: skip
        tablet.groups.set(Group.objects.filter(name=rollen.AUSGABESTELLE))
        tablet.ausgabestellen.set([stelle])


def tablet_zugang() -> tuple[str, str] | None:
    """(Name der Ausgabestelle, Beschreibung) für die Anmeldeseite der Demo."""
    konto = get_user_model().objects.filter(username=TABLET).select_related("stelle").first()
    if konto is None or konto.stelle is None:
        return None
    return konto.stelle.name, "Tablet am Einlass (Konto der Ausgabestelle)"


def _medien_leeren() -> None:
    wurzel = Path(settings.MEDIA_ROOT)
    if wurzel.is_dir():
        for eintrag in wurzel.iterdir():
            if eintrag.is_dir():
                shutil.rmtree(eintrag)
            else:
                eintrag.unlink()


def _grundlagen() -> None:
    """Was sonst die Migrationen anlegen: Rollen und Dokumentkategorien."""
    rollen.vorgaben_wiederherstellen()
    Rolle.objects.update(zwei_faktor_pflicht=False)  # Demo: Einrichtung ist gesperrt
    for name, monate in import_module("apps.kunden.migrations.0013_dokumente").VORGABEN:
        Dokumentart.objects.get_or_create(bezeichnung=name, defaults={"aufbewahren_monate": monate})
    for name, nur_personal in import_module("apps.konten.migrations.0006_dokumente").VORGABEN:
        DokumentKategorie.objects.get_or_create(name=name, defaults={"nur_personal": nur_personal})
    e = TafelEinstellungen.laden()
    e.name = "Demo-Tafel Musterstadt"
    e.strasse, e.plz, e.ort = "Musterweg 1", "12345", "Musterstadt"
    e.bundesland = "NW"
    e.save()


def _konten() -> dict:
    konten = {}
    for name, vorname, nachname, namen, fest in KONTEN:
        b = get_user_model().objects.create_user(
            username=name, password=settings.DEMO_PASSWORT, first_name=vorname,
            last_name=nachname, email=f"{name}@example.org",
        )  # fmt: skip
        b.is_superuser = name == "demo-admin"  # ohne is_staff: kein Zugang zur Django-Verwaltung
        if fest:
            b.beschaeftigung = b.Beschaeftigung.FEST
        b.save()
        b.groups.set(Group.objects.filter(name__in=namen))
        Stammdaten.objects.create(
            benutzer=b, strasse="Beispielstraße 2", plz="12345", ort="Musterstadt",
            eintritt=dt.date(2024, 1, 1), fs_klassen="B" if fest else "",
        )  # fmt: skip
        konten[name] = b
    return konten


def _kunden(admin, heute) -> None:
    merkmale.feste_anlegen()  # u. a. „schwerbehindert“ für die Beispieldaten
    dateien = {d.name: d.read_bytes() for d in sorted(BEISPIELE.glob("*.csv"))}
    # Erst die Beispieldateien der Dokumentation prüfen, dann um erfundene Haushalte ergänzen
    # (je Kundengruppe 30 bis 50) und zusammen einlesen.
    for stand in (dateien, None):
        ergebnis = importieren.pruefen(stand or demo_daten.kundenstamm(dateien, heute), heute)
        if ergebnis.fehler:
            raise ImproperlyConfigured(f"Beispieldaten fehlerhaft: {ergebnis.fehler}")
    importieren.uebernehmen(
        ergebnis.daten, benutzer=admin, dateien=ergebnis.dateien,
        pruefsumme=ergebnis.pruefsumme, anzahl_warnungen=len(ergebnis.warnungen),
    )  # fmt: skip


def _fuellen(konten: dict, heute) -> None:
    """Die übrigen Bereiche mit erfundenen Daten füllen, damit sich alles ausprobieren lässt."""
    demo_daten.team()
    demo_daten.adressen_mitglieder_spenden(heute)
    demo_daten.antraege(heute)
    demo_daten.tickets(konten)
    demo_daten.abrechnung(konten, heute)
    demo_daten.serienbriefe()
    demo_daten.dienstplaene(heute)
    demo_daten.touren()
    demo_daten.kalender(heute)
    demo_daten.einladungen(heute)


def _arbeitszeit(fest, heute) -> None:
    Arbeitsvertrag.objects.create(
        benutzer=fest, beginn=heute.replace(month=1, day=1), taetigkeit="Fahrdienst",
        wochenstunden=Decimal("30"), urlaubstage=Decimal("30"), stundenlohn=Decimal("14.50"),
        monatslohn=Decimal("1885.00"),
    )  # fmt: skip
    zeitzone = timezone.get_current_timezone()
    for tage in range(1, 8):
        tag = heute - dt.timedelta(days=tage)
        if tag.weekday() < 5:
            Zeitbuchung.objects.create(
                benutzer=fest,
                beginn=dt.datetime.combine(tag, dt.time(8, 0), zeitzone),
                ende=dt.datetime.combine(tag, dt.time(14, 30), zeitzone),
            )
