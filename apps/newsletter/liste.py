"""Regeln der Empfängerliste des Newsletters (ADR 0292): einlesen, abbestellen, wieder anmelden.

Von selbst kommt niemand in die Liste. „Adressen einlesen“ sucht je Gruppe die E-Mail-Adressen,
die bintafeln kennt, und trägt nur ein, was nach der Vorschau bestätigt wurde. Wer abbestellt
hat, wird dabei nie wieder angemeldet."""

from dataclasses import dataclass

from django.core import signing
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.newsletter.models import GRUPPEN, Empfaenger

RECHT = "newsletter.verwalten"
# Gruppen, die sich einlesen lassen („selbst“ entsteht nur durch eigene Anmeldung)
EINLESBAR = tuple(g for g, _ in GRUPPEN if g != "selbst")
UEBER_LINK = "über den Link in der Mail"
_SALZ = "newsletter-abbestellen"


@dataclass
class Fund:
    email: str
    name: str
    sprache: str = ""  # zweite Sprache, nur bei Kunden


def _kunden() -> list[Fund]:
    """Heutige Kunden mit E-Mail-Adresse: nie Beendete, Verstorbene oder Gesperrte und nie, wer
    schon keine Einladungen per E-Mail möchte."""
    from apps.ausgabe.models import EinladungAbmeldung
    from apps.kunden import wechsel
    from apps.kunden.models import Haushalt, Sperre

    heute = timezone.localdate()
    gesperrt = set(
        Sperre.objects.filter(Q(bis__isnull=True) | Q(bis__gte=heute), von__lte=heute)
        .values_list("haushalt_id", flat=True)
    )  # fmt: skip
    abgemeldet = set(EinladungAbmeldung.objects.values_list("kundennummer", flat=True))
    haushalte = (
        Haushalt.objects.exclude(email="")
        .exclude(status__in=[*Haushalt.NICHT_MEHR, Haushalt.Status.GESPERRT])
        .prefetch_related("personen")
        .order_by("kundennummer")
    )
    funde = []
    for h in haushalte:
        if h.pk in gesperrt or h.kundennummer in abgemeldet:
            continue
        hp = next((p for p in h.personen.all() if p.ist_hauptperson), None)
        zweite = wechsel.zweitsprache_von(hp)
        name = f"{hp.vorname} {hp.nachname}".strip() if hp else ""
        funde.append(Fund(h.email, name, zweite.code if zweite else ""))
    return funde


def _adressen(gruppe: str) -> list[Fund]:
    from apps.adressen.models import Adresse
    from apps.mitglieder.models import Mitglied

    heute = timezone.localdate()
    if gruppe == "spender":
        pks = Adresse.objects.filter(spenden__isnull=False).values("pk")
    elif gruppe == "mitglied":
        pks = Mitglied.objects.filter(
            Q(austritt__isnull=True) | Q(austritt__gte=heute), eintritt__lte=heute
        ).values("adresse_id")
    else:
        # wie die Liste „Ehrenamtliche“ unter „Verein → Team“ (ADR 0098)
        from apps.konten.verwaltung import EHEMALIGE_KATEGORIE

        pks = Adresse.objects.filter(
            konto__is_active=True, konto__stelle__isnull=True,
            konto__beschaeftigung="ehrenamtlich",
        ).exclude(kategorien__name=EHEMALIGE_KATEGORIE).values("pk")  # fmt: skip
    adressen = Adresse.objects.filter(pk__in=pks).select_related("konto")
    return [Fund(a.mail, a.name) for a in adressen.order_by("nachname", "vorname") if a.mail]


def funde(gruppe: str) -> list[Fund]:
    """Die E-Mail-Adressen einer Gruppe, jede nur einmal."""
    if gruppe not in EINLESBAR:
        raise ValueError(gruppe)
    gesehen, ergebnis = set(), []
    for f in _kunden() if gruppe == "kunde" else _adressen(gruppe):
        f.email = f.email.strip().lower()
        if f.email and f.email not in gesehen:
            gesehen.add(f.email)
            ergebnis.append(f)
    return ergebnis


def vorschau(gruppen=EINLESBAR) -> list[dict]:
    """Je Gruppe: wie viele Adressen es gibt, wie viele neu in die Liste kämen, wie viele schon
    darin stehen (und die Gruppe dazubekämen) und wie viele abbestellt haben."""
    vorhanden = {e.email: e for e in Empfaenger.objects.all()}
    titel = dict(GRUPPEN)
    zeilen = []
    for g in gruppen:
        zahl = {"gruppe": g, "titel": titel[g], "gefunden": 0, "neu": 0, "dazu": 0,
                "schon": 0, "abbestellt": 0}  # fmt: skip
        for f in funde(g):
            zahl["gefunden"] += 1
            e = vorhanden.get(f.email)
            if e is None:
                zahl["neu"] += 1
            elif not e.angemeldet:
                zahl["abbestellt"] += 1
            elif getattr(e, g):
                zahl["schon"] += 1
            else:
                zahl["dazu"] += 1
        zeilen.append(zahl)
    return zeilen


@transaction.atomic
def einlesen(gruppen) -> dict[str, int]:
    """Trägt die Adressen der gewählten Gruppen ein. Neue Adressen kommen dazu, vorhandene
    bekommen die Gruppe (und einen fehlenden Namen); wer abbestellt hat, bleibt abbestellt.
    Nichts wird entfernt."""
    zahl = {"neu": 0, "dazu": 0}
    vorhanden = {e.email: e for e in Empfaenger.objects.select_for_update()}
    for g in gruppen:
        for f in funde(g):
            e = vorhanden.get(f.email)
            if e is None:
                e = Empfaenger(email=f.email, name=f.name, sprache=f.sprache, **{g: True})
                e.save()
                vorhanden[f.email] = e
                zahl["neu"] += 1
                continue
            felder = []
            if not getattr(e, g):
                setattr(e, g, True)
                felder.append(g)
                if e.angemeldet:
                    zahl["dazu"] += 1
            if not e.name and f.name:
                e.name = f.name
                felder.append("name")
            if not e.sprache and f.sprache:
                e.sprache = f.sprache
                felder.append("sprache")
            if felder:
                e.save(update_fields=felder)
    return zahl


def abbestellen(e: Empfaenger, durch: str = UEBER_LINK) -> bool:
    """Meldet die Adresse vom Newsletter ab. Sie bleibt in der Liste stehen, damit das Einlesen
    sie nicht wieder einträgt. ``False``, wenn sie schon abbestellt war."""
    if not e.angemeldet:
        return False
    e.stand = Empfaenger.Stand.ABBESTELLT
    e.abbestellt_am = timezone.now()
    e.abbestellt_durch = durch[:150]
    e.save(update_fields=["stand", "abbestellt_am", "abbestellt_durch"])
    return True


def anmelden(e: Empfaenger) -> bool:
    """Meldet eine abbestellte Adresse wieder an (von Hand oder durch eigene Anmeldung)."""
    if e.angemeldet:
        return False
    e.stand = Empfaenger.Stand.ANGEMELDET
    e.abbestellt_am = None
    e.abbestellt_durch = ""
    e.save(update_fields=["stand", "abbestellt_am", "abbestellt_durch"])
    return True


def marke(e: Empfaenger) -> str:
    """Der Teil des Links „Newsletter abbestellen“: unterschrieben, nichts wird dafür gespeichert.
    Er gilt ohne Frist – auch ein alter Newsletter lässt sich noch abbestellen."""
    return signing.dumps(e.pk, salt=_SALZ)


def aus_marke(wert: str) -> Empfaenger | None:
    try:
        pk = signing.loads(wert, salt=_SALZ)
    except signing.BadSignature:
        return None
    return Empfaenger.objects.filter(pk=pk).first()


def zahlen() -> dict[str, int]:
    alle = Empfaenger.objects.all()
    an = alle.filter(stand=Empfaenger.Stand.ANGEMELDET)
    zahl = {"alle": alle.count(), "an": an.count()}
    zahl["ab"] = zahl["alle"] - zahl["an"]
    for g, _ in GRUPPEN:
        zahl[g] = an.filter(**{g: True}).count()
    return zahl
