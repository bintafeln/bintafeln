"""Keine Zahlenfelder „Reihenfolge“ mehr (ADR 0223, 0224): Rollen, Übergabe-Notizen und die
Reihenfolge der Ausgabestellen in der Wochenübersicht. Alle Daten sind erfunden."""

import pytest
from django.contrib.auth.models import Group
from django.urls import reverse

from apps.core.models import TafelEinstellungen, UebergabeNotiz
from apps.konten.models import Rolle
from apps.kunden.models import Ausgabestelle

pytestmark = pytest.mark.django_db


def test_rollen_per_pfeil(admin_client):
    # Zu jeder Gruppe entsteht die Rolle von selbst
    a = Rolle.objects.get(gruppe=Group.objects.create(name="Muster A"))
    b = Rolle.objects.get(gruppe=Group.objects.create(name="Muster B"))
    assert b.reihenfolge > a.reihenfolge  # neue Rolle kommt ans Ende
    seite = admin_client.get(reverse("konten:rollen")).content.decode()
    assert reverse("core:reihenfolge", args=["konten.rollen"]) in seite
    assert f'data-pk="{a.pk}"' in seite
    antwort = admin_client.post(reverse("core:reihenfolge", args=["konten.rollen"]),
                                {"pk": [b.pk, a.pk]})  # fmt: skip
    assert antwort.status_code < 400
    seite = admin_client.get(reverse("konten:rollen")).content.decode()
    assert seite.index("Muster B") < seite.index("Muster A")
    formular = admin_client.get(reverse("konten:rolle", args=[a.pk])).content.decode()
    assert 'name="reihenfolge"' not in formular


def test_uebergabe_notizen_per_pfeil(admin_client):
    erste = UebergabeNotiz.objects.create(titel="Server und Hoster")
    zweite = UebergabeNotiz.objects.create(titel="Domain")
    assert zweite.reihenfolge > erste.reihenfolge
    seite = admin_client.get(reverse("core:anleitung")).content.decode()
    assert reverse("core:reihenfolge", args=["core.uebergabe"]) in seite
    admin_client.post(reverse("core:reihenfolge", args=["core.uebergabe"]),
                      {"pk": [zweite.pk, erste.pk]})  # fmt: skip
    assert [n.titel for n in UebergabeNotiz.objects.all()] == ["Domain", "Server und Hoster"]
    formular = admin_client.get(reverse("core:anleitung_notiz", args=[erste.pk])).content.decode()
    assert 'name="reihenfolge"' not in formular


def test_wochenuebersicht_ohne_zahlenfeld(admin_client):
    t = TafelEinstellungen.laden()
    t.module = [*t.module, "wochenuebersicht"]
    t.save()
    Ausgabestelle.objects.create(name="Mitte")
    seite = admin_client.get(reverse("wochenuebersicht:reihenfolge")).content.decode()
    assert "<tbody data-reihenfolge>" in seite and 'class="reihenfolge-spalte"' in seite
    assert "Kleinere Zahlen" not in seite
