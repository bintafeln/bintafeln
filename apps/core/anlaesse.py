"""Kleine Überraschungen auf der Anmeldeseite an Festtagen (ADR 0079).

``anlass(tag)`` sagt, ob an einem Tag etwas über den Bildschirm zieht; ``szene()`` liefert die
Zufallswerte (Höhen, Verzögerungen, Farben) für die Vorlage ``includes/anlass.html``. Alles ist
reines CSS mit gezeichneten SVG-Figuren, läuft einmal je Aufruf und bleibt bei „Bewegung
reduzieren“ aus. Abschaltbar in den Anmelde-Einstellungen.

Auf der Anmeldeseite allein sieht sie kaum jemand: Das Gerät fährt hoch, die Seite lädt, und bis
jemand davorsteht, ist alles vorbei. Deshalb zieht sie zusätzlich über die erste Seite, die jemand
angemeldet öffnet – einmal je Tag und Gerät (``nach_anmeldung()``).
"""

import datetime as dt
import random

from apps.core.feiertage import ostersonntag

ANLAESSE = {
    "halloween": "Halloween: Fledermäuse",
    "karneval": "Karneval: Luftschlangen und Konfetti",
    "ostern": "Ostern: zwei Osterhasen",
    "nikolaus": "Nikolaus: der Nikolaus im Schlitten",
    "weihnachten": "Weihnachten: der Nikolaus im Schlitten",
}
# Kleiner Schmuck in der Ecke angemeldeter Seiten (ADR 0260): Name → (Bild, Gruß beim Klick)
SCHMUCK = {
    "advent": ("Weihnachtsgesteck mit Kerze", "Schöne Weihnachtszeit"),
    "ostern": ("Osterei", "Schöne Ostertage"),
}
SCHMUCK_ANTEIL = None  # nur für Tests: fester Anteil statt der Einstellung der Tafel
NACH_ANMELDUNG = True  # nur für Tests: aus, damit Abläufe und Handbuch-Bilder gleich bleiben
GESEHEN = "anlass_gesehen"  # Sitzung: Tag, an dem die Überraschung auf diesem Gerät lief
FARBEN = ["#e63946", "#f4a261", "#2a9d8f", "#457b9d", "#e9c46a", "#9b5de5", "#f15bb5", "#00bbf9"]


def anlass(tag: dt.date) -> str | None:
    """Kennung des Anlasses an ``tag`` oder None."""
    if tag.month == 10 and 24 <= tag.day <= 31:
        return "halloween"
    if tag.month == 12 and 5 <= tag.day <= 7:
        return "nikolaus"  # Vorabend, der Tag selbst und der Tag danach
    if tag.month == 12 and 20 <= tag.day <= 26:
        return "weihnachten"  # ab vier Tagen vor Heiligabend bis zum zweiten Feiertag
    ostern = ostersonntag(tag.year)
    if ostern - dt.timedelta(days=7) <= tag <= ostern + dt.timedelta(days=1):
        return "ostern"  # Palmsonntag bis Ostermontag
    if ostern - dt.timedelta(days=52) <= tag <= ostern - dt.timedelta(days=47):
        return "karneval"  # Weiberfastnacht bis Veilchendienstag
    return None


def erster_advent(jahr: int) -> dt.date:
    """Erster Adventssonntag: drei Wochen vor dem vierten (letzter Sonntag bis Heiligabend)."""
    heiligabend = dt.date(jahr, 12, 24)
    vierter = heiligabend - dt.timedelta(days=(heiligabend.weekday() + 1) % 7)
    return vierter - dt.timedelta(days=21)


def schmuck(tag: dt.date) -> str | None:
    """Kennung des Schmucks an ``tag``: Adventszeit bis Heiligabend, Ostern ± eine Woche."""
    if erster_advent(tag.year) <= tag <= dt.date(tag.year, 12, 24):
        return "advent"
    ostern = ostersonntag(tag.year)
    if ostern - dt.timedelta(days=7) <= tag <= ostern + dt.timedelta(days=7):
        return "ostern"
    return None


def fuer_seite(request, zufall: random.Random | None = None) -> dict:
    """Kontext für angemeldete Seiten: {"schmuck": name, "schmuck_gruss": …} oder leer.
    Erscheint nur auf einem Teil der Seiten; ``?schmuck=advent`` zeigt ihn zur Vorschau."""
    from django.utils import timezone

    from apps.konten.models import AnmeldeEinstellungen

    vorschau = request.GET.get("schmuck", "")
    if vorschau in SCHMUCK:
        name = vorschau
    else:
        name = schmuck(timezone.localdate())
        z = zufall or random.Random()  # noqa: S311 – Dekoration, kein Geheimnis
        if name:
            zahl = z.random()
            if SCHMUCK_ANTEIL is not None and zahl >= SCHMUCK_ANTEIL:
                name = None  # fester Anteil (Tests): ohne die Einstellung zu lesen
            else:
                e = AnmeldeEinstellungen.laden()
                # wie oft: Einstellung der Tafel (Vorgabe 25 % = etwa jede vierte Seite)
                anteil = e.schmuck_prozent / 100 if SCHMUCK_ANTEIL is None else SCHMUCK_ANTEIL
                if not e.ueberraschungen or zahl >= anteil:
                    name = None
    if not name:
        return {}
    bild, gruss = SCHMUCK[name]
    return {"schmuck": name, "schmuck_bild": bild, "schmuck_gruss": gruss}


def szene(name: str, zufall: random.Random | None = None) -> dict:
    """Werte für die Animation: jede Figur etwas anders, damit es lebendig aussieht."""
    z = zufall or random.Random()  # noqa: S311 – Dekoration, kein Geheimnis

    def teile(anzahl, **bereiche):
        # als Text mit Punkt: die deutsche Zahlenformatierung der Vorlagen schriebe ein Komma
        return [
            {k: f"{z.uniform(*b):.2f}" for k, b in bereiche.items()} | {"farbe": z.choice(FARBEN)}
            for _ in range(anzahl)
        ]

    if name == "halloween":
        return {"figuren": teile(5, hoehe=(8, 60), verz=(0, 2.5), dauer=(5, 8), groesse=(80, 150),
                                 takt=(0.16, 0.28))}  # fmt: skip
    if name == "karneval":
        return {
            "figuren": teile(6, hoehe=(20, 70), verz=(0, 1.5), dauer=(3, 5), groesse=(90, 160)),
            "konfetti": teile(45, links=(0, 100), verz=(0, 3), dauer=(3, 6), dreh=(180, 900)),
        }
    if name in ("nikolaus", "weihnachten"):
        return {
            "figuren": teile(1, hoehe=(8, 18), verz=(0.3, 0.6), dauer=(9, 10), groesse=(1, 1)),
            "flocken": teile(30, links=(0, 100), verz=(0, 6), dauer=(5, 9), groesse=(10, 24)),
        }
    if name == "ostern":
        # Zwei Hasen, der zweite von rechts; Boden, Takt und Sprunghöhe je Hase verschieden
        return {"figuren": [
            teile(1, boden=(2, 6), verz=(0.2, 0.6), dauer=(8, 10), takt=(1.6, 2.1), hoch=(9, 13),
                  groesse=(110, 150))[0],
            teile(1, boden=(14, 24), verz=(1.2, 2.2), dauer=(9, 12), takt=(1.2, 1.6),
                  hoch=(6, 10), groesse=(80, 110))[0],
        ]}  # fmt: skip
    return {}


def fuer_anmeldung(request) -> dict:
    """Kontext für die Anmeldeseite: {"anlass": name, "szene": …} oder leer.
    ``?anlass=halloween`` zeigt einen Anlass zur Vorschau, unabhängig vom Datum."""
    from django.utils import timezone

    from apps.konten.models import AnmeldeEinstellungen

    vorschau = request.GET.get("anlass", "")
    if vorschau in ANLAESSE:
        name = vorschau
    elif AnmeldeEinstellungen.laden().ueberraschungen:
        name = anlass(timezone.localdate())
    else:
        name = None
    return {"anlass": name, "szene": szene(name)} if name else {}


def nach_anmeldung(request) -> dict:
    """Kontext für die erste Seite, die jemand an einem Festtag angemeldet öffnet: einmal je Tag
    und Gerät (gemerkt in der Sitzung), nie in nachgeladenen Teilen einer Seite.
    ``?anlass=ostern`` zeigt einen Anlass zur Vorschau, ohne etwas zu merken."""
    from django.utils import timezone

    from apps.konten.models import AnmeldeEinstellungen

    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return {}
    if request.headers.get("HX-Request"):
        return {}
    vorschau = request.GET.get("anlass", "")
    if vorschau in ANLAESSE:
        return {"anlass": vorschau, "szene": szene(vorschau)}
    if not NACH_ANMELDUNG:
        return {}
    heute = timezone.localdate()
    name = anlass(heute)
    if not name or request.session.get(GESEHEN) == heute.isoformat():
        return {}
    if not AnmeldeEinstellungen.laden().ueberraschungen:
        return {}
    request.session[GESEHEN] = heute.isoformat()
    return {"anlass": name, "szene": szene(name)}
