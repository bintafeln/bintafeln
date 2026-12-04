"""Keine Werkzeuge aus der Testphase im Betrieb (ADR 0227): kein Produktivstart, keine
Musterdaten. Alle Daten sind erfunden."""

import importlib

import pytest
from django.apps import apps
from django.core.management import call_command
from django.core.management.base import CommandError
from django.urls import NoReverseMatch, reverse

from apps.konten import rechte
from apps.konten.models import Rolle

pytestmark = pytest.mark.django_db


def test_produktivstart_und_musterdaten_gibt_es_nicht(admin_client):
    with pytest.raises(NoReverseMatch):
        reverse("core:produktivstart")
    assert admin_client.get("/produktivstart/").status_code == 404
    assert "system.produktivstart" not in rechte.ALLE
    assert "Produktivstart" not in admin_client.get("/").content.decode()
    with pytest.raises(CommandError):
        call_command("musterdaten", "--ja")


def test_migration_nimmt_das_recht_aus_den_rollen():
    rolle = Rolle.objects.first()
    rolle.rechte = [*rolle.rechte, "system.produktivstart"]
    rolle.save()
    migration = importlib.import_module("apps.konten.migrations.0052_recht_produktivstart_weg")
    migration.recht_nehmen(apps, None)
    rolle.refresh_from_db()
    assert "system.produktivstart" not in rolle.rechte
