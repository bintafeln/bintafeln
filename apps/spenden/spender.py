"""Der Spender auf der Seite „Spende erfassen“: Name frei eingeben, bintafeln sucht ihn im
Adressbuch; wer dort nicht steht, wird als neue Adresse angelegt. Ein angeklickter Vorschlag
schreibt nur den Namen ins Feld und merkt sich die Adresse im versteckten Feld ``adresse``."""

import re

from django.db.models import Q

from apps.adressen.models import Adresse

# Woran man eine Organisation erkennt; alles andere gilt als Person
ORGANISATION = re.compile(
    r"&|\b(gmbh|mbh|ag|kg|ohg|ug|gbr|e\.\s?v\.?|ev|e\.\s?k\.?|stiftung|verein|firma|gemeinde|"
    r"kirche|kirchengemeinde|pfarrei|schule|apotheke|praxis|bank|sparkasse|club|genossenschaft)\b",
    re.IGNORECASE,
)

# Was Vorschläge brauchen – mehr wird beim Suchen nicht geladen
FELDER = ("art", "organisation", "anrede", "titel", "vorname", "nachname", "anrede2", "vorname2",
          "nachname2", "zweite_zuerst", "strasse", "plz", "ort", "nummer")  # fmt: skip


def zusatz(a: Adresse) -> str:
    """Kleingedruckt neben dem Namen: Anschrift und Nummer im Adressbuch (bei Mitgliedern die
    Mitgliedsnummer) – damit lassen sich gleiche Namen unterscheiden."""
    ort = " ".join(t for t in (a.plz, a.ort) if t)
    teile = [", ".join(t for t in (a.strasse, ort) if t)]
    if a.nummer_anzeige:
        teile.append(f"Nr. {a.nummer_anzeige}")
    return " · ".join(t for t in teile if t)


def suchen(text: str, grenze: int = 30) -> list[Adresse]:
    """Adressen, in deren Namen alle eingegebenen Wörter vorkommen (ab drei Zeichen)."""
    woerter = [w for w in re.split(r"[\s,;]+", text or "") if w]
    if not woerter or len("".join(woerter)) < 3:
        return []
    adressen = Adresse.objects.select_related("mitglied").only(*FELDER, "mitglied__nummer")
    for wort in woerter[:6]:
        adressen = adressen.filter(
            Q(organisation__icontains=wort) | Q(vorname__icontains=wort)
            | Q(nachname__icontains=wort) | Q(vorname2__icontains=wort)
            | Q(nachname2__icontains=wort)
        )  # fmt: skip
    return list(adressen.order_by("nachname", "vorname", "organisation", "pk")[:grenze])


def gleich(a: str, b: str) -> bool:
    return " ".join(a.casefold().split()) == " ".join(b.casefold().split())


def finden(text: str) -> tuple[Adresse | None, str]:
    """Die Adresse zum eingegebenen Namen, wenn genau eine so heißt. ``(None, "")`` heißt: nicht
    im Adressbuch, neu anlegen; ``(None, fehler)``: mehrere heißen so, bitte einen Vorschlag
    wählen."""
    name = (text or "").strip()
    gleiche = [a for a in suchen(name, grenze=200) if gleich(a.name, name)]
    if len(gleiche) == 1:
        return gleiche[0], ""
    if gleiche:
        return None, (f"Im Adressbuch heißen {len(gleiche)} Adressen so. Bitte den passenden "
                      "Vorschlag unter dem Feld anklicken.")  # fmt: skip
    return None, ""


def neue_adresse(text: str) -> Adresse:
    """Eine neue (noch nicht gespeicherte) Adresse aus dem frei eingegebenen Namen.
    „Mustermann, Erika“ (Nachname vor dem Komma) wird zu Erika Mustermann."""
    name = " ".join((text or "").split())
    if ORGANISATION.search(name):
        return Adresse(art=Adresse.Art.ORGANISATION, organisation=name[:200])
    if name.count(",") == 1:
        nach, vor = (t.strip() for t in name.split(","))
        if nach and vor:
            return Adresse(art=Adresse.Art.PERSON, vorname=vor[:100], nachname=nach[:100])
    *vorn, nachname = name.replace(",", " ").split() or [""]
    return Adresse(art=Adresse.Art.PERSON, vorname=" ".join(vorn)[:100], nachname=nachname[:100])
