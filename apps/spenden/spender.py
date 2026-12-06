"""Der Spender auf der Seite „Spende erfassen“: Name frei eingeben, bintafeln sucht ihn im
Adressbuch; wer dort nicht steht, wird als neue Adresse angelegt."""

import re

from django.db.models import Q

from apps.adressen.models import Adresse

# Vorschläge tragen die Adressnummer am Ende – daran wird der gewählte Eintrag wiedererkannt
NUMMER = re.compile(r"\s*\[Nr\.\s*(\d+)\]\s*$")
# Woran man eine Organisation erkennt; alles andere gilt als Person
ORGANISATION = re.compile(
    r"&|\b(gmbh|mbh|ag|kg|ohg|ug|gbr|e\.\s?v\.?|ev|e\.\s?k\.?|stiftung|verein|firma|gemeinde|"
    r"kirche|kirchengemeinde|pfarrei|schule|apotheke|praxis|bank|sparkasse|club|genossenschaft)\b",
    re.IGNORECASE,
)


# Was Vorschläge und Bezeichnung brauchen – mehr wird beim Suchen nicht geladen
FELDER = ("art", "organisation", "anrede", "titel", "vorname", "nachname", "anrede2", "vorname2",
          "nachname2", "zweite_zuerst", "plz", "ort", "nummer")  # fmt: skip


def bezeichnung(a: Adresse) -> str:
    """So steht ein Spender im Feld, wenn er gewählt ist: Name, Ort und Adressnummer."""
    ort = " ".join(t for t in (a.plz, a.ort) if t)
    return f"{a.name}{', ' + ort if ort else ''} [Nr. {a.nummer}]"


def ort_nummer(a: Adresse) -> str:
    """Kleingedruckt im Vorschlag: Ort und Adressnummer (zum Unterscheiden gleicher Namen)."""
    ort = " ".join(t for t in (a.plz, a.ort) if t)
    return f"{ort + ' · ' if ort else ''}Nr. {a.nummer}"


def _woerter(text: str) -> list[str]:
    return [w for w in re.split(r"[\s,;]+", NUMMER.sub("", text or "")) if w]


def suchen(text: str, grenze: int = 30) -> list[Adresse]:
    """Adressen, in deren Namen alle eingegebenen Wörter vorkommen (ab drei Zeichen)."""
    woerter = _woerter(text)
    if not woerter or len("".join(woerter)) < 3:
        return []
    adressen = Adresse.objects.only(*FELDER)
    for wort in woerter[:6]:
        adressen = adressen.filter(
            Q(organisation__icontains=wort) | Q(vorname__icontains=wort)
            | Q(nachname__icontains=wort) | Q(vorname2__icontains=wort)
            | Q(nachname2__icontains=wort)
        )  # fmt: skip
    return list(adressen.order_by("nachname", "vorname", "organisation", "pk")[:grenze])


def _gleich(a: str, b: str) -> bool:
    return " ".join(a.casefold().split()) == " ".join(b.casefold().split())


def finden(text: str) -> tuple[Adresse | None, str]:
    """Die Adresse zum eingegebenen Text: ein gewählter Vorschlag (mit Adressnummer) oder genau
    eine Adresse mit diesem Namen. ``(None, "")`` heißt: nicht im Adressbuch, neu anlegen;
    ``(None, fehler)``: mehrere passen, der Name allein reicht nicht."""
    treffer = NUMMER.search(text or "")
    if treffer:
        a = Adresse.objects.filter(nummer=int(treffer.group(1))).first()
        if a:
            return a, ""
    name = NUMMER.sub("", text or "").strip()
    gleiche = [a for a in suchen(name, grenze=200) if _gleich(a.name, name)]
    if len(gleiche) == 1:
        return gleiche[0], ""
    if gleiche:
        return None, (f"Im Adressbuch heißen {len(gleiche)} Adressen so. Bitte einen Vorschlag "
                      "mit Ort und Nummer wählen.")  # fmt: skip
    return None, ""


def neue_adresse(text: str) -> Adresse:
    """Eine neue (noch nicht gespeicherte) Adresse aus dem frei eingegebenen Namen.
    „Mustermann, Erika“ (Nachname vor dem Komma) wird zu Erika Mustermann."""
    name = " ".join(NUMMER.sub("", text or "").split())
    if ORGANISATION.search(name):
        return Adresse(art=Adresse.Art.ORGANISATION, organisation=name[:200])
    if name.count(",") == 1:
        nach, vor = (t.strip() for t in name.split(","))
        if nach and vor:
            return Adresse(art=Adresse.Art.PERSON, vorname=vor[:100], nachname=nach[:100])
    *vorn, nachname = name.replace(",", " ").split() or [""]
    return Adresse(art=Adresse.Art.PERSON, vorname=" ".join(vorn)[:100], nachname=nachname[:100])
