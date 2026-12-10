"""Alles zu Mails steht bei der Post: „Post und Formulare → Einstellungen → E-Mail“ usw., nicht
mehr in der Systemsteuerung."""

import pytest
from django.test import RequestFactory

from apps.core.menue import menue

pytestmark = pytest.mark.django_db


def _teile(benutzer):
    anfrage = RequestFactory().get("/")
    anfrage.user = benutzer
    b = {x["titel"]: x for x in menue(anfrage)}
    teile = lambda x: {t["titel"]: [e["titel"] for e in t["eintraege"]]  # noqa: E731
                       for t in (x.get("gruppen") or x.get("abschnitte") or [])}  # fmt: skip
    return teile(b["Post und Formulare"]), teile(b["Einstellungen"])


def test_mails_unter_post(admin):
    post, einstellungen = _teile(admin)
    assert post["Einstellungen"] == ["E-Mail", "Mail-Empfänger", "Gesendete Mails"]
    for e in ("E-Mail", "Mail-Empfänger", "Gesendete Mails"):
        assert e not in einstellungen["Systemsteuerung"]
