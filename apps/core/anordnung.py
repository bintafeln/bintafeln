"""Kacheln und Abschnitte einer Seite je Person anordnen (ADR 0225).

Seiten mit verschiebbaren Abschnitten (Statistik, Spendenentwicklung, Statistik der Touren)
melden sich mit ``seite()`` an (in ``AppConfig.ready``). Im Browser stehen die Abschnitte in
einem Behälter ``data-anordnen="{% url 'core:anordnung' kennung %}"``, jeder mit
``data-anordnen-id`` und einem Griff ``.anordnen-griff`` (``static/js/anordnen.js``). Die
gewählte Reihenfolge liegt am Konto in ``Benutzer.listen_spalten_aus`` unter
``anordnung:<kennung>`` – wie die Spaltenfolge der Listen, und wie diese von
„Werkseinstellungen“ vergessen. Abschnitte, die die Person noch nicht einsortiert hat (neu oder
erst durch ein Recht sichtbar), folgen dem Abschnitt, hinter dem sie üblicherweise stehen.
"""

import re

_SEITEN: set[str] = set()
_ID = re.compile(r"^[\w-]{1,60}$")
HOECHSTENS = 100


def seite(kennung: str) -> None:
    _SEITEN.add(kennung)


def bekannt(kennung: str) -> bool:
    return kennung in _SEITEN


def _schluessel(kennung: str) -> str:
    return f"anordnung:{kennung}"


def folge(benutzer, kennung: str) -> list[str]:
    """Die gespeicherte Reihenfolge der Person, leer ohne eigene Wahl."""
    daten = getattr(benutzer, "listen_spalten_aus", None) or {}
    return list(daten.get(_schluessel(kennung), []))


def eigene(benutzer, kennung: str) -> bool:
    return bool(folge(benutzer, kennung))


def ordnen(benutzer, kennung: str, eintraege: list, id_von=lambda e: e["id"]) -> list:
    """``eintraege`` in der Reihenfolge der Person; ohne eigene Wahl unverändert."""
    gemerkt = folge(benutzer, kennung)
    if not gemerkt:
        return list(eintraege)
    rang = {k: i for i, k in enumerate(gemerkt)}
    # Nicht einsortierte behalten ihre Stelle relativ zum vorigen einsortierten Eintrag
    ergebnis, letzter = [], -1
    for nr, e in enumerate(eintraege):
        r = rang.get(id_von(e))
        if r is not None:
            letzter = r
        ergebnis.append(((letzter, 0 if r is not None else 1, nr), e))
    return [e for _, e in sorted(ergebnis, key=lambda t: t[0])]


def speichern(benutzer, kennung: str, ids: list[str] | None) -> None:
    """Merkt die Reihenfolge ``ids``; ``None`` oder leer vergisst sie („Zurücksetzen“)."""
    daten = dict(getattr(benutzer, "listen_spalten_aus", None) or {})
    ids = list(dict.fromkeys(i for i in ids or [] if _ID.match(i)))[:HOECHSTENS]
    if ids:
        daten[_schluessel(kennung)] = ids
    else:
        daten.pop(_schluessel(kennung), None)
    benutzer.listen_spalten_aus = daten
    benutzer.save(update_fields=["listen_spalten_aus"])
