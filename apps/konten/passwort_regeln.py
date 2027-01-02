"""Passwort-Bedingungen unter dem Feld, die beim Tippen grün werden (static/js/passwort_regeln.js).

Welche Bedingungen gelten, sagt allein ``AUTH_PASSWORD_VALIDATORS``: Die Liste entsteht daraus und
kann deshalb nichts anderes versprechen, als der Server beim Speichern prüft. Eine Prüfung, die der
Browser nicht kennt, steht mit ihrem Text in der Liste, wird aber nicht grün. Das Passwort selbst
geht beim Tippen nirgendwohin – geprüft wird im Browser, verbindlich erst beim Speichern.
"""

import re

from django.contrib.auth import password_validation as pv
from django.template.loader import render_to_string

from apps.konten.validierung import KeineLeerzeichenValidator

VORLAGE = "konten/_passwort_regeln.html"
LEERZEICHEN = {"art": "leerzeichen", "text": "Keine Leerzeichen"}


def _haeufige(pruefung, mindestens: int) -> list[str]:
    """Nur die häufigen Passwörter, die nicht schon an einer anderen Bedingung scheitern."""
    return sorted(
        p
        for p in pruefung.passwords
        if len(p) >= mindestens and not p.isdigit() and not re.search(r"\s", p)
    )


def bedingungen(benutzer=None) -> tuple[list[dict], dict]:
    """Die geltenden Bedingungen und was der Browser zum Prüfen braucht."""
    pruefungen = pv.get_default_password_validators()
    mindestens = max((p.min_length for p in pruefungen
                      if isinstance(p, pv.MinimumLengthValidator)), default=0)  # fmt: skip
    regeln, daten = [], {}
    for p in pruefungen:
        if isinstance(p, pv.MinimumLengthValidator):
            regeln.append({"art": "laenge", "text": f"Mindestens {p.min_length} Zeichen",
                           "min": p.min_length})  # fmt: skip
        elif isinstance(p, pv.NumericPasswordValidator):
            regeln.append({"art": "nicht-nur-zahlen", "text": "Nicht nur Zahlen – mindestens ein "
                           "Buchstabe oder Sonderzeichen"})  # fmt: skip
        elif isinstance(p, KeineLeerzeichenValidator):
            regeln.append(LEERZEICHEN)
        elif isinstance(p, pv.UserAttributeSimilarityValidator):
            regeln.append({"art": "aehnlich", "text": "Nicht zu ähnlich wie Benutzername, Name "
                           "oder E-Mail-Adresse"})  # fmt: skip
            daten["grenze"] = p.max_similarity
            werte = (getattr(benutzer, a, None) for a in p.user_attributes)
            daten["angaben"] = [w for w in werte if w and isinstance(w, str)]
        elif isinstance(p, pv.CommonPasswordValidator):
            regeln.append({"art": "haeufig", "text": "Kein häufig benutztes Passwort"})
            daten["haeufige"] = _haeufige(p, mindestens)
        else:
            regeln.append({"art": "", "text": p.get_help_text()})
    # Die einfachen Bedingungen zuerst
    folge = ["laenge", "nicht-nur-zahlen", "leerzeichen", "aehnlich", "haeufig", ""]
    return sorted(regeln, key=lambda r: folge.index(r["art"])), daten


def _id(form, feld: str) -> str:
    # Nicht über form[feld]: Das merkt sich den bisherigen Hilfetext
    return form.fields[feld].widget.attrs.get("id") or form.auto_id % form.add_prefix(feld)


def anbringen(form, feld: str, wiederholung: str, *, benutzer=None, angaben_aus=(),
              alle=True) -> None:  # fmt: skip
    """Setzt die Bedingungen als Hilfe unter beide Passwortfelder des Formulars. ``angaben_aus``:
    Felder desselben Formulars, denen das Passwort nicht ähneln darf (Ersteinrichtung).
    ``alle=False``: Konten der Ausgabestellen, nur „keine Leerzeichen“."""
    regeln, daten = bedingungen(benutzer) if alle else ([LEERZEICHEN], {})
    feld_id = _id(form, feld)
    form.fields[feld].help_text = render_to_string(VORLAGE, {
        "feld_id": feld_id, "regeln": regeln, "daten": daten, "daten_id": f"{feld_id}_regeln",
        "angaben_aus": " ".join(_id(form, f) for f in angaben_aus)})  # fmt: skip
    form.fields[wiederholung].help_text = render_to_string(VORLAGE, {
        "feld_id": _id(form, wiederholung),
        "regeln": [{"art": "gleich", "text": "Beide Passwörter stimmen überein",
                    "mit": feld_id}]})  # fmt: skip
