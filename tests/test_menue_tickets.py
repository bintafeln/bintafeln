"""„Tickets“ steht im Menü links unter „Einstellungen“, nicht zwischen den Arbeitsbereichen."""

import pytest
from django.test import RequestFactory

from apps.core.menue import menue
from apps.core.models import TafelEinstellungen
from apps.konten import rollen

pytestmark = pytest.mark.django_db


def namen(benutzer):
    anfrage = RequestFactory().get("/")
    anfrage.user = benutzer
    return [b["titel"] for b in menue(anfrage)]


def test_tickets_unter_einstellungen(admin_user, benutzer_mit_rolle):
    t = TafelEinstellungen.laden()
    t.module = ["tickets", "touren", "fahrdienst"]
    t.save()
    alle = namen(admin_user)
    assert alle.index("Tickets") == alle.index("Einstellungen") + 1
    assert "Dienstpläne und Touren" in alle and "Touren" not in alle
    assert alle.index("Tickets") < alle.index("Hilfe")
    # wer keine Einstellungen sieht, hat „Tickets“ trotzdem unten, vor der Hilfe
    ohne = namen(benutzer_mit_rolle("helferin", rollen.AUSGABESTELLE))
    assert "Einstellungen" not in ohne and ohne.index("Tickets") == ohne.index("Hilfe") - 1
