"""Änderungen, die bintafeln von selbst macht (Löschfristen), im Änderungsprotokoll kennzeichnen.

Die Löschfristen laufen beim Aufruf der Startseite. Ohne diesen Rahmen stünde im Protokoll die
Person, deren Aufruf sie ausgelöst hat – als hätte sie selbst gelöscht. In ``automatisch()``
bekommt jeder Eintrag keine Person, dafür ``additional_data["automatisch"]`` mit dem Grund.
"""

import contextlib
import itertools

from auditlog.context import auditlog_value
from auditlog.models import LogEntry
from django.db.models.signals import pre_save

LOESCHFRIST = "Löschfrist"
_zaehler = itertools.count()


@contextlib.contextmanager
def automatisch(grund: str = LOESCHFRIST):
    kennung = ("bintafeln-automatisch", next(_zaehler))
    # Eigener Stand: der Empfänger der Middleware hält ihn nicht für seinen und setzt keine Person
    token = auditlog_value.set({"signal_duid": kennung})

    def kennzeichnen(sender, instance, **kwargs):
        instance.actor = None
        instance.actor_email = None
        instance.remote_addr = None
        instance.additional_data = {**(instance.additional_data or {}), "automatisch": grund}

    pre_save.connect(kennzeichnen, sender=LogEntry, dispatch_uid=kennung, weak=False)
    try:
        yield
    finally:
        pre_save.disconnect(sender=LogEntry, dispatch_uid=kennung)
        auditlog_value.reset(token)


def grund(eintrag) -> str | None:
    """Grund, wenn bintafeln den Eintrag von selbst gemacht hat, sonst ``None``."""
    daten = eintrag.additional_data
    return daten.get("automatisch") if isinstance(daten, dict) else None
