"""Reihenfolge von Listen ziehen statt Zahlen eintippen (ADR 0223, 0224).

Listen, deren Einträge einzeln auf eigenen Seiten bearbeitet werden, melden sich hier mit
``registrieren()`` an (z. B. in ``AppConfig.ready``): Kennung der Liste, Modell und das Recht, mit
dem man sie ordnen darf. Die Liste im Browser (``<tbody data-reihenfolge-liste="…">``, Zeilen mit
``data-pk``) schickt nach jedem Verschieben die Kennungen in der neuen Reihenfolge an
``core:reihenfolge``; ``speichern()`` vergibt 10, 20, 30 … Neue Einträge kommen ans Ende
(``ans_ende``, vor dem ersten Speichern) – die Reihenfolge steht deshalb in keinem Formular mehr.
"""

from dataclasses import dataclass

from django.db import transaction
from django.db.models import Max
from django.db.models.signals import pre_save

from apps.konten import rollen


@dataclass(frozen=True)
class Liste:
    modell: type
    recht: str
    feld: str = "reihenfolge"


_LISTEN: dict[str, Liste] = {}


def registrieren(kennung: str, modell, recht: str, feld: str = "reihenfolge") -> None:
    _LISTEN[kennung] = Liste(modell, recht, feld)
    pre_save.connect(ans_ende, sender=modell, dispatch_uid=f"reihenfolge-{kennung}")


def liste(kennung: str) -> Liste | None:
    return _LISTEN.get(kennung)


def darf(benutzer, kennung: str) -> bool:
    eintrag = liste(kennung)
    return bool(eintrag) and rollen.hat_recht(benutzer, eintrag.recht)


def ans_ende(sender, instance, raw=False, **kwargs) -> None:
    """Ein neuer Eintrag ohne eigene Zahl kommt hinter den letzten."""
    if raw or not instance._state.adding:
        return
    for eintrag in _LISTEN.values():
        if eintrag.modell is sender:
            feld = sender._meta.get_field(eintrag.feld)
            if getattr(instance, eintrag.feld) not in (None, 0, feld.default):
                return
            hoechste = sender.objects.aggregate(m=Max(eintrag.feld))["m"] or 0
            setattr(instance, eintrag.feld, hoechste + 10)
            return


def speichern(kennung: str, pks: list[int]) -> int:
    """Gibt den genannten Einträgen 10, 20, 30 … in dieser Reihenfolge; andere bleiben, wie sie
    sind. Gibt die Zahl der geänderten Einträge zurück."""
    eintrag = _LISTEN[kennung]
    objekte = eintrag.modell.objects.in_bulk(pks)
    geaendert = 0
    with transaction.atomic():
        for nr, pk in enumerate((p for p in pks if p in objekte), start=1):
            obj = objekte[pk]
            if getattr(obj, eintrag.feld) != nr * 10:
                setattr(obj, eintrag.feld, nr * 10)
                obj.save(update_fields=[eintrag.feld])  # über save(): das Protokoll sieht es
                geaendert += 1
    return geaendert
