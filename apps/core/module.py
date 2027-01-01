"""Zuschaltbare Module (ADR 0049).

Ein Modul ist eine eigene App unter ``apps/`` mit einer Datei ``modul.py``, die ein Objekt
``MODUL`` (``Modul``) bereitstellt. Darin stehen Rechte, Menüeinträge, Handbuch-Kapitel und die
Adressen des Moduls. Der übrige Code kennt Module nur über diese Datei: Rechtekatalog, Menü und
Handbuch sammeln die Beiträge ein, die ``ModulMiddleware`` sperrt die Adressen ausgeschalteter
Module (404).

Welche Module es gibt, steht in ``settings.BINTAFELN_MODULE``; welche eingeschaltet sind, legt
jede Tafel in den Tafel-Einstellungen fest (``TafelEinstellungen.module``). Ausgeschaltete Module
behalten ihre Daten; ihre Tabellen bleiben bestehen, damit Updates und Sicherungen gleich laufen.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from functools import cache
from importlib import import_module

from django.conf import settings
from django.http import Http404


@dataclass(frozen=True)
class Aushangseite:
    """Eine Seitenart für Aushang-Monitore (ADR 0080), angeboten von einem Modul."""

    kennung: str  # eindeutig über alle Module, z. B. "dienstplan"
    titel: str  # in der Auswahl, z. B. „Dienstplan einer Ausgabestelle“
    recht: str  # wer die Seite auf einen Aushang setzen darf
    # auswahl() -> [(wert, text)], z. B. die Ausgabestellen; leer = keine Wahl nötig
    auswahl: Callable
    # folien(wert, von, bis) -> [(titel, html, adresse, kurz)]: was der Monitor für den Zeitraum
    # zeigt (nur Namen, nie Kontaktdaten; der Monitor braucht keine Anmeldung), die Seite im
    # Programm zum Ändern (für den QR-Code) und die Aufschrift des Knopfs oben (z. B.
    # „Fahrer Oktober“). Plätze, die sich am Monitor ändern lassen, tragen
    # data-platz="<kennung>|…" im HTML.
    folien: Callable
    # Ändern am Monitor mit persönlicher PIN (optional): platz(teil) -> dict für den Dialog oder
    # None ({"titel", "wer", "wer_konto", "status", "kann_ausfallen", "gruende",
    # "frei": [(wert, name, konto)], "hat_ersatz", "recht"}; ``recht`` = wer alles ändern darf);
    # aendern(teil, daten, person, von, basis) -> Meldung. ``person`` ist das per PIN bestätigte
    # Konto; das Modul prüft, was es darf (sich austragen, selbst einspringen, mit ``recht``
    # alles) und wirft sonst ValueError mit verständlichem Text. ``teil`` ist data-platz ohne
    # die Kennung, ``basis`` die Adresse von bintafeln (für Links in Benachrichtigungen).
    # Statt Ausfall und Ersatz kann ein Platz eine Zu- oder Absage sein: platz() liefert dann
    # {"titel", "wer", "wer_konto", "status", "recht", "selbst": bool, "antwort":
    # {"begleitung_max", "begleitung"}}, die Aktionen heißen "zusagen" und "absagen" (Angabe
    # "begleitung").
    platz: Callable | None = None
    aendern: Callable | None = None
    # Monitore mit dieser Seite bieten in der Vorgabe das Stempeln der Arbeitszeit an
    stempeln_standard: bool = False


@dataclass(frozen=True)
class Bildschirm:
    """Ein Monitor eines Moduls, den andere Seiten als kleine Vorschau zeigen können (ADR 0230),
    z. B. der Kundenmonitor einer Ausgabestelle neben seinem Schalter."""

    kennung: str  # eindeutig über alle Module, z. B. "aufruf:3"
    titel: str  # in der Auswahl, z. B. „Kundenmonitor Nordstadt“
    adresse: str  # Vorschau für angemeldete Konten – nie mit einem Geräte-Schlüssel darin
    recht: str  # wer die Vorschau sehen darf


@dataclass(frozen=True)
class Monitorinhalt:
    """Eine Seite eines Moduls, die vorübergehend auf einem Monitor eines anderen Moduls laufen
    kann (ADR 0269), z. B. der Finanzbericht auf dem Kundenmonitor. Der Monitor ist nicht
    angemeldet: ``seite`` zeigt nur, was ohnehin öffentlich sein darf (Summen, keine Namen)."""

    kennung: str  # eindeutig über alle Module, z. B. "bank.finanzbericht"
    titel: str  # z. B. „Finanzbericht“
    recht: str  # wer die Seite auf einen Monitor legen und dort steuern darf
    # seite(request, daten, folgen) -> HttpResponse: die Seite für den Monitor; ``folgen`` ist die
    # Adresse, von der sie Folie und Schritt holt (oder "" für eine Seite ohne Schritte)
    seite: Callable
    # zurueck(daten) -> Adresse der Seite zum Steuern (dorthin geht es nach dem Starten)
    zurueck: Callable
    parameter: tuple[str, ...] = ()  # erlaubte Angaben aus der Adresse, z. B. ("jahr",)


@dataclass(frozen=True)
class Modul:
    kennung: str
    titel: str
    beschreibung: str
    app_label: str
    # Adressanfänge, die nur bei eingeschaltetem Modul erreichbar sind (z. B. "/aufruf/"); der
    # erste bekommt ``<app>.urls``, weitere ihre URL-Datei aus ``weitere_urls``
    pfade: tuple[str, ...] = ()
    # (Adressanfang, URL-Modul), z. B. öffentliche Seiten außerhalb des ersten Pfads:
    # (("/warten/", "apps.aufruf.urls_warten"),); der Adressanfang gehört auch in ``pfade``
    weitere_urls: tuple[tuple[str, str], ...] = ()
    # (code, bezeichnung, hilfe) – Bereich im Rechtekatalog ist der Titel des Moduls
    rechte: tuple[tuple[str, str, str], ...] = ()
    # Rechte der mitgelieferten Rollen beim ersten Anlegen (wie rechte.VORGABEN)
    vorgaben: dict[str, tuple[str, ...]] = field(default_factory=dict)
    # (kennung, titel, rechte) – Vorlage ``hilfe/<kennung>.html`` liegt in der App
    kapitel: tuple[tuple[str, str, tuple[str, ...]], ...] = ()
    # Teil des Handbuchs, in dem die Kapitel stehen (leer = „Zusätzliche Module“)
    hilfe_teil: str = ""
    # Das Modul bringt Spendenbelege aus einem anderen Programm mit. Gibt es solche Module und ist
    # keines eingeschaltet, bietet der Dankesbrief hochgeladene Belege nicht an (fremdbelege()).
    fremdbelege: bool = False
    # menue(eintrag) -> [(bereich, [(recht, eintrag), …]), …]; "Einstellungen/<Gruppe>" hängt
    # die Einträge an ein Untermenü der Einstellungen (z. B. "Einstellungen/Ausgabe"). Sonst
    # "Bereich" oder "Bereich/Abschnitt" des Menüs (Ausgabestelle, Kunden, Verein, Auswertungen,
    # apps/core/menue.py); ein unbekannter Bereich kommt als eigener Bereich dazu.
    menue: Callable | None = None
    # Datensicherung (ADR 0037): Bereich der Modelle und vorübergehende Modelle ("app.modell")
    sicherung_bereich: str = "einstellungen"
    sicherung_ausgenommen: tuple[str, ...] = ()
    # Hinweise für die Einlass-Karte eines Haushalts: einlass(haushalt, heute, stelle) ->
    # [{"text": …, "farbe": "gruen" | "gelb" | "rot" | "info", optional "ampel": Text für die
    # Bewertung und "wort": Wort unter der Ampel (z. B. zu früh: Gelb blinkt zur Farbe dazu),
    # "knopf": {"recht", "url", "text", "erklaerung"} (kleiner POST-Knopf mit Erklärungsblase)}]
    einlass: Callable | None = None
    # Auskunft nach Art. 15 zu einem Antrag: auskunft_antrag(antrag, pdf) schreibt eigene
    # Abschnitte. Läuft auch bei ausgeschaltetem Modul (die Daten sind ja gespeichert).
    auskunft_antrag: Callable | None = None
    # Auskunft nach Art. 15 zu einem Haushalt: auskunft_haushalt(haushalt, pdf); läuft auch bei
    # ausgeschaltetem Modul.
    auskunft_haushalt: Callable | None = None
    # Auskunft nach Art. 15 zu Mitarbeitenden: auskunft_mitarbeiter(benutzer, pdf); läuft auch
    # bei ausgeschaltetem Modul.
    auskunft_mitarbeiter: Callable | None = None
    # Auskunft nach Art. 15 zu einer Adresse im Adressbuch: auskunft_adresse(adresse, pdf); läuft
    # auch bei ausgeschaltetem Modul.
    auskunft_adresse: Callable | None = None
    # Fristen und Automatik (z. B. Status nach Tagen, Löschfristen); läuft wie die Fristen der
    # übrigen Apps beim Aufruf der Startseite, nur bei eingeschaltetem Modul. Aufruf ohne Argumente.
    fristen: Callable | None = None
    # Läuft alle fünf Minuten im Befehl ``benachrichtigungen_senden`` (nur bei eingeschaltetem
    # Modul), z. B. Nachrichten, die zu einer bestimmten Zeit fällig werden. Ohne Argumente,
    # Ergebnis: Zahl der verschickten Nachrichten (oder None).
    regelmaessig: Callable | None = None
    # Abschnitt unter einem Eintrag der Pflege-Listen (Kunden → Einstellungen, z. B. eine
    # Schließzeit): eintrag_seite(request, art, eintrag) -> HTML oder "" (``art`` wie in
    # ``kunden.views_bearbeiten.LISTEN``; Rechte prüft das Modul)
    eintrag_seite: Callable | None = None
    # Abschnitt unter einer ganzen Pflege-Liste: liste_seite(request, art) -> HTML oder ""
    # (z. B. unter den Schließzeiten der Ausgabestellen die der anderen Stationen der Touren)
    liste_seite: Callable | None = None
    # Ein Modul führt eine Pflege-Liste auf einer eigenen Seite, die mehr zeigt (z. B. die
    # Schließzeiten der Ausgabestellen zusammen mit denen der Stationen): liste_ersatz(art) ->
    # Adresse oder None. Die Liste des Kerns leitet dann dorthin, das Menü zeigt gleich dorthin.
    liste_ersatz: Callable | None = None
    # Vorlage, die angemeldeten Personen rechts in der Kopfzeile erscheint (z. B. Wetter).
    # Sie sollte ihren Inhalt nachladen (hx-trigger="load"), damit die Seite nicht wartet.
    kopfzeile: str = ""
    # Vorlage unter dem Menü links (z. B. Aufruf-Steuerung); prüft selbst Rechte und lädt nach.
    seitenleiste: str = ""
    # Suche im Seitenkopf (Bereich „Listen und Einstellungen“): suchen(benutzer, begriff, grenze)
    # -> [(Titel, Adresse, Zusatz)]; das Modul prüft selbst die Rechte.
    suchen: Callable | None = None
    # Beitrag zur Startseite unter der Begrüßung: startseite(request) -> HTML (render_to_string)
    startseite: Callable | None = None
    # Beitrag direkt unter der Begrüßung, noch vor dem Schnellzugriff – nur für das, was die
    # Person heute als Erstes braucht (z. B. „Ihre Tour heute“): startseite_oben(request) -> HTML
    startseite_oben: Callable | None = None
    # Meldung im Kasten der Begrüßung („Hallo …“), zwischen den anderen Meldungen – für Warnungen,
    # die jeder, der sie sehen darf, sofort bemerken soll (z. B. offene Fenster):
    # begruessung(request) -> HTML; das Modul prüft selbst die Rechte
    begruessung: Callable | None = None
    # Eigene Texte mit Übersetzungen, für die Seite „Übersetzungen“ der Systemsteuerung (ADR 0290):
    # uebersetzungen() -> [apps.core.uebersetzungen.Bereich]
    uebersetzungen: Callable | None = None
    # Knöpfe im Kasten „Schnellzugriff“ der Startseite: schnellzugriff(request) -> [Knopf]
    # (``apps.core.module.Knopf``); nur, was die Person darf
    schnellzugriff: Callable | None = None
    # Steht auf der Startseite nach den Beiträgen der anderen Module (die Link-Kacheln: Meldungen
    # wie „Fenster offen“ gehören darüber, nicht darunter)
    startseite_unten: bool = False
    # Eigene Übernahmen auf der Seite „Daten importieren“: datenimport(request) ->
    # [{"titel", "beschreibung", "url"}]; das Modul prüft selbst die Rechte. So stehen alle
    # Importwege an einer Stelle, statt als eigene Menüpunkte.
    datenimport: Callable | None = None
    # Seiten für Aushang-Monitore (ADR 0080): aushang() -> [Aushangseite, …]
    aushang: Callable | None = None
    # Kachel auf „Mein Konto“: mein_konto(request) -> HTML (render_to_string, ein
    # <div class="konto-kachel"> mit <h2>) oder ""
    mein_konto: Callable | None = None
    # Abschnitt auf der Seite einer Person unter „Verträge & Zeiten“: personal_seite(request,
    # person, jahr) -> HTML oder "" (nur bei eingeschaltetem Modul; Rechte prüft das Modul)
    personal_seite: Callable | None = None
    # Teil B der Betriebsanleitung (ADR 0213): anleitung(request) -> [(Überschrift, [(Angabe,
    # Wert)])] – was in dieser Installation eingerichtet ist, nie Passwörter, PINs oder Schlüssel
    anleitung: Callable | None = None
    # Abschnitt auf der Seite einer Spende: spende_seite(request, spende) -> HTML oder "" (nur
    # bei eingeschaltetem Modul; Rechte prüft das Modul)
    spende_seite: Callable | None = None
    # Abschnitt auf „Verein → Mitglieder → Jahreshauptversammlung“ (ADR 0262):
    # versammlung(request, tag) -> HTML oder "" (das Modul prüft die Rechte selbst)
    versammlung: Callable | None = None
    # Eigene Hauptbereiche des Menüs, die unter „Einstellungen“ stehen statt nach den
    # Dienstplänen (z. B. „Tickets“: gehört zu keinem Arbeitsbereich)
    menue_unten: tuple[str, ...] = ()
    # Eigene Einsätze auf der gemeinsamen Seite „Meine Einsätze“ (Dienstpläne): einsaetze_recht
    # ist das Recht, mit dem die Seite im Menü steht; meine_einsaetze(request) -> HTML (ein
    # <section class="karte"> mit <h2>) oder "".
    meine_einsaetze: Callable | None = None
    # Monitore für kleine Vorschauen auf anderen Seiten (ADR 0230): bildschirme() -> [Bildschirm]
    bildschirme: Callable | None = None
    # Seiten, die vorübergehend auf einem fremden Monitor laufen können (ADR 0269):
    # monitorinhalte() -> [Monitorinhalt]
    monitorinhalte: Callable | None = None
    # Ein Modul mit Monitoren bietet an, Monitorinhalte dort zu zeigen (ADR 0269):
    # auf_monitor(request, inhalt, daten) -> HTML (Knopf bzw. Stand mit „Monitor zurückgeben“)
    auf_monitor: Callable | None = None
    einsaetze_recht: str = ""
    # Abschnitt auf der Antragsseite (apps/antraege): antrag(request, antrag) -> HTML oder "".
    # So zeigt z. B. die Warteliste ihre Aktionen (Status, Einladen, Anmerkungen) direkt auf der
    # ganzen Antragsseite, statt auf einer eigenen Seite.
    antrag: Callable | None = None
    # Status eines Antrags, wenn das Modul ihn führt: antrag_status(request, antrag) -> HTML/"".
    # Ersetzt oben auf der Antragsseite die Auswahl neu/in Bearbeitung/erledigt/abgelehnt, damit es
    # nur einen Status gibt (z. B. den der Warteliste, aus dem der Antragsstatus folgt).
    antrag_status: Callable | None = None
    # Ziel nach abgeschlossener Aufnahme eines Antrags: nach_aufnahme(request, antrag) ->
    # (url, text) oder None. Die Seite „Aufnahme abgeschlossen“ bietet es als ersten Weg zurück an
    # (z. B. die Warteliste: zurück zur Terminliste des Tages).
    nach_aufnahme: Callable | None = None
    # Arten von Benachrichtigungen des Moduls (apps.core.benachrichtigung.Art, ADR 0086)
    benachrichtigungen: tuple = ()
    # Weitere Mails des Moduls für die Übersicht „Mail-Empfänger“ (apps.core.mailuebersicht.Mail)
    mails: tuple = ()
    # Adresse für das Ausweis-Element „QR-Code Wartezeit“: ausweis_qr(haushalt) -> URL oder ""
    ausweis_qr: Callable | None = None
    # Termine für das Modul Kalender (ADR 0250): kalender(benutzer, von, bis) -> [{"titel",
    # "beginn", "ende", "ganztags", optional "ort", "beschreibung", "link", "uid"}] oder None, wenn
    # die Person sie nicht sehen darf. Mit von=None nur diese Prüfung (Liste darf leer sein).
    kalender: Callable | None = None
    # Dieselben Termine ohne Blick auf eine Person, für den Kalender beim Anbieter (ADR 0291):
    # kalender_alle(von, bis) -> Liste wie bei ``kalender``, jeder Eintrag mit fester "uid". Nur
    # anbieten, wenn die Termine das Programm verlassen dürfen – nie Namen oder Personendaten.
    kalender_alle: Callable | None = None
    # Eigene Einsätze in „Mein Kalender“ (ADR 0253): meine_termine(benutzer, von, bis) -> Liste
    # wie bei ``kalender`` oder None, wenn die Person keine haben kann (von=None: nur prüfen).
    # Nur lesen, ohne Erinnerung.
    meine_termine: Callable | None = None
    # Rechte, die das Modul einem Konto wieder entzieht (z. B. je Ausgabestelle):
    # rechte_entzug(benutzer) -> set[str]. Greift in rollen.rechte_von, also auch für Menü und
    # Ansichten (recht_erforderlich).
    rechte_entzug: Callable | None = None


@cache
def alle() -> tuple[Modul, ...]:
    """Alle installierten Module in der Reihenfolge von ``settings.BINTAFELN_MODULE``."""
    return tuple(import_module(f"{app}.modul").MODUL for app in settings.BINTAFELN_MODULE)


def eingeschaltet() -> set[str]:
    from apps.core.models import TafelEinstellungen

    gewaehlt = set(TafelEinstellungen.laden().module or [])
    return {m.kennung for m in alle() if m.kennung in gewaehlt}


def fremdbelege() -> bool:
    """Darf der Dankesbrief hochgeladene Belege aus einem anderen Programm anbieten? Ja, solange
    kein Modul dafür zuständig ist oder eines davon eingeschaltet ist."""
    zustaendig = {m.kennung for m in alle() if m.fremdbelege}
    return not zustaendig or bool(zustaendig & eingeschaltet())


def aktiv(kennung: str) -> bool:
    return kennung in eingeschaltet()


def bildschirme() -> list[Bildschirm]:
    """Alle Monitore der eingeschalteten Module, die sich als Vorschau zeigen lassen."""
    an = eingeschaltet()
    return [b for m in alle() if m.kennung in an and m.bildschirme for b in m.bildschirme()]


_KERN_INHALTE: dict[str, Monitorinhalt] = {}


def monitorinhalt_anmelden(inhalt: Monitorinhalt) -> None:
    """Ein Monitorinhalt aus dem Kern (keinem zuschaltbaren Modul), z. B. die Tagesordnung der
    Jahreshauptversammlung – angemeldet in ``AppConfig.ready``."""
    _KERN_INHALTE[inhalt.kennung] = inhalt


def monitorinhalte() -> dict[str, Monitorinhalt]:
    """Alle Monitorinhalte des Kerns und der eingeschalteten Module nach Kennung (ADR 0269)."""
    an = eingeschaltet()
    return _KERN_INHALTE | {i.kennung: i for m in alle() if m.kennung in an and m.monitorinhalte
                            for i in m.monitorinhalte()}  # fmt: skip


def auf_monitor(request, kennung: str, daten: dict) -> str:
    """Knöpfe „Auf Monitor zeigen“ (wenn ein eingeschaltetes Modul Monitore anbietet) und „Auf
    anderem Bildschirm zeigen“ (Link, ADR 0271) bzw. der laufende Stand für einen Monitorinhalt –
    nur mit dem Recht des Inhalts, sonst ""."""
    from apps.konten import rollen

    inhalt = monitorinhalte().get(kennung)
    if inhalt is None or not rollen.hat_recht(request.user, inhalt.recht):
        return ""
    from apps.core import bildschirmlink

    an = eingeschaltet()
    teile = [m.auf_monitor(request, inhalt, daten) for m in alle()
             if m.kennung in an and m.auf_monitor]  # fmt: skip
    # Immer dabei, auch ohne ein Modul mit Monitoren: Link für einen anderen Bildschirm (ADR 0271)
    teile.append(bildschirmlink.steuer_html(request, inhalt, daten))
    return "".join(t for t in teile if t)


def ausgeschaltete_rechte() -> set[str]:
    an = eingeschaltet()
    return {code for m in alle() if m.kennung not in an for code, _, _ in m.rechte}


def entzogene_rechte(benutzer) -> set[str]:
    """Rechte, die eingeschaltete Module diesem Konto gezielt entziehen (ADR 0049)."""
    an = eingeschaltet()
    entzogen: set[str] = set()
    for m in alle():
        if m.kennung in an and m.rechte_entzug:
            entzogen |= m.rechte_entzug(benutzer)
    return entzogen


def einlass_hinweise(haushalt, heute, stelle) -> list[dict]:
    """Hinweise der eingeschalteten Module für die Einlass-Karte, je mit Titel des Moduls."""
    an = eingeschaltet()
    return [{**h, "modul": m.titel} for m in alle() if m.kennung in an and m.einlass
            for h in m.einlass(haushalt, heute, stelle)]  # fmt: skip


def auskunft_antrag(antrag, pdf) -> None:
    for m in alle():
        if m.auskunft_antrag:
            m.auskunft_antrag(antrag, pdf)


def auskunft_haushalt(haushalt, pdf) -> None:
    for m in alle():
        if m.auskunft_haushalt:
            m.auskunft_haushalt(haushalt, pdf)


def auskunft_adresse(adresse, pdf) -> None:
    for m in alle():
        if m.auskunft_adresse:
            m.auskunft_adresse(adresse, pdf)


def auskunft_mitarbeiter(benutzer, pdf) -> None:
    for m in alle():
        if m.auskunft_mitarbeiter:
            m.auskunft_mitarbeiter(benutzer, pdf)


def fristen_anwenden() -> None:
    """Fristen aller eingeschalteten Module."""
    an = eingeschaltet()
    for m in alle():
        if m.kennung in an and m.fristen:
            m.fristen()


def suchen(benutzer, begriff: str, grenze: int) -> list:
    """Treffer der eingeschalteten Module für die Suche im Seitenkopf."""
    from apps.core.suche import Treffer

    an = eingeschaltet()
    return [Treffer(*t) for m in alle() if m.kennung in an and m.suchen
            for t in m.suchen(benutzer, begriff, grenze)]  # fmt: skip


def ausweis_qr(haushalt) -> str:
    """Adresse für den QR-Code auf dem Ausweis (erstes eingeschaltetes Modul, das eine liefert)."""
    an = eingeschaltet()
    for m in alle():
        if m.kennung in an and m.ausweis_qr and (adresse := m.ausweis_qr(haushalt)):
            return adresse
    return ""


def startseite(request) -> list[str]:
    """HTML-Beiträge der eingeschalteten Module für die Startseite (leere fallen weg)."""
    an = eingeschaltet()
    module = [m for m in alle() if m.kennung in an and m.startseite]
    module.sort(key=lambda m: m.startseite_unten)  # stabil: sonst die Reihenfolge der Module
    teile = [m.startseite(request) for m in module]
    return [t for t in teile if t]


def begruessung(request) -> list[str]:
    """HTML-Meldungen der Module im Kasten der Begrüßung (leere fallen weg)."""
    an = eingeschaltet()
    teile = [m.begruessung(request) for m in alle() if m.kennung in an and m.begruessung]
    return [t for t in teile if t]


def startseite_oben(request) -> list[str]:
    """HTML-Beiträge direkt unter der Begrüßung, vor dem Schnellzugriff (leere fallen weg)."""
    an = eingeschaltet()
    teile = [m.startseite_oben(request) for m in alle() if m.kennung in an and m.startseite_oben]
    return [t for t in teile if t]


@dataclass(frozen=True)
class Knopf:
    """Ein Knopf im Kasten „Schnellzugriff“ der Startseite."""

    text: str  # mit Symbol vorneweg, z. B. „💶 Bar buchen“
    adresse: str
    kennung: str = ""  # id des Knopfs, z. B. für Tests


def schnellzugriff(request) -> list[Knopf]:
    """Knöpfe der eingeschalteten Module für den Kasten „Schnellzugriff“ der Startseite."""
    an = eingeschaltet()
    return [k for m in alle() if m.kennung in an and m.schnellzugriff
            for k in m.schnellzugriff(request)]  # fmt: skip


def datenimport(request) -> list[dict]:
    """Übernahmen der eingeschalteten Module für die Seite „Daten importieren“."""
    an = eingeschaltet()
    return [e for m in alle() if m.kennung in an and m.datenimport for e in m.datenimport(request)]


def mein_konto(request) -> list[str]:
    """HTML-Abschnitte der eingeschalteten Module für „Mein Konto“ (leere fallen weg)."""
    an = eingeschaltet()
    teile = [m.mein_konto(request) for m in alle() if m.kennung in an and m.mein_konto]
    return [t for t in teile if t]


def personal_seite(request, person, jahr) -> list[str]:
    an = eingeschaltet()
    teile = [m.personal_seite(request, person, jahr) for m in alle()
             if m.kennung in an and m.personal_seite]  # fmt: skip
    return [t for t in teile if t]


def spende_seite(request, spende) -> list[str]:
    an = eingeschaltet()
    teile = [m.spende_seite(request, spende) for m in alle()
             if m.kennung in an and m.spende_seite]  # fmt: skip
    return [t for t in teile if t]


def versammlung(request, tag) -> list[str]:
    an = eingeschaltet()
    teile = [m.versammlung(request, tag) for m in alle() if m.kennung in an and m.versammlung]
    return [t for t in teile if t]


def meine_einsaetze(request) -> list[str]:
    """HTML-Abschnitte der eingeschalteten Module für „Meine Einsätze“ (leere fallen weg)."""
    an = eingeschaltet()
    teile = [m.meine_einsaetze(request) for m in alle()
             if m.kennung in an and m.meine_einsaetze]  # fmt: skip
    return [t for t in teile if t]


def einsaetze_rechte() -> set[str]:
    """Rechte, mit denen „Meine Einsätze“ im Menü steht (eines genügt)."""
    an = eingeschaltet()
    return {m.einsaetze_recht for m in alle() if m.kennung in an and m.meine_einsaetze}


def antrag(request, antrag) -> list[str]:
    """HTML-Abschnitte der eingeschalteten Module für die Antragsseite (leere fallen weg)."""
    an = eingeschaltet()
    teile = [m.antrag(request, antrag) for m in alle() if m.kennung in an and m.antrag]
    return [t for t in teile if t]


def antrag_status(request, antrag) -> str:
    """Status-Anzeige eines eingeschalteten Moduls für die Antragsseite, sonst ""."""
    an = eingeschaltet()
    for m in alle():
        if m.kennung in an and m.antrag_status and (html := m.antrag_status(request, antrag)):
            return html
    return ""


def nach_aufnahme(request, antrag) -> tuple[str, str] | None:
    """Erstes Ziel eines eingeschalteten Moduls nach der Aufnahme eines Antrags, sonst None."""
    an = eingeschaltet()
    for m in alle():
        if m.kennung in an and m.nach_aufnahme and (ziel := m.nach_aufnahme(request, antrag)):
            return ziel
    return None


def aushangseiten() -> dict[str, Aushangseite]:
    """Seitenarten der eingeschalteten Module für Aushang-Monitore, nach Kennung."""
    an = eingeschaltet()
    return {s.kennung: s for m in alle() if m.kennung in an and m.aushang for s in m.aushang()}


def kopfzeile() -> list[str]:
    """Vorlagen der eingeschalteten Module für die Kopfzeile."""
    an = eingeschaltet()
    return [m.kopfzeile for m in alle() if m.kennung in an and m.kopfzeile]


def seitenleiste() -> list[str]:
    """Vorlagen der eingeschalteten Module unter dem Menü links."""
    an = eingeschaltet()
    return [m.seitenleiste for m in alle() if m.kennung in an and m.seitenleiste]


def auswahl() -> list[tuple[str, str]]:
    """Für das Auswahlfeld in den Tafel-Einstellungen."""
    return [(m.kennung, f"{m.titel} – {m.beschreibung}") for m in alle()]


class ModulMiddleware:
    """Adressen ausgeschalteter Module gibt es nicht (404)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        for m in alle():
            if request.path.startswith(m.pfade) and not aktiv(m.kennung):
                raise Http404("Dieses Modul ist ausgeschaltet.")
        return self.get_response(request)
