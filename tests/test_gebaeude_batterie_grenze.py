"""Batteriewarnung: Vorgabe 20 % – Home Assistant meldet meist nur 10er-Schritte, die Eule kommt
also schon bei 10 % und nicht erst bei 0 %."""

import importlib

import pytest
from django.apps import apps as django_apps

from apps.gebaeude.models import GebaeudeEinstellungen

pytestmark = pytest.mark.django_db
migration = importlib.import_module("apps.gebaeude.migrations.0005_batteriegrenze_20")


def test_vorgabe_ist_20():
    assert GebaeudeEinstellungen.laden().warnen_unter == 20


@pytest.mark.parametrize(("vorher", "nachher"), [(10, 20), (25, 25), (0, 0)])
def test_alte_vorgabe_wird_20_eigene_bleibt(vorher, nachher):
    e = GebaeudeEinstellungen.laden()
    e.warnen_unter = vorher
    e.save()
    migration.auf_20(django_apps, None)
    assert GebaeudeEinstellungen.laden().warnen_unter == nachher


def test_zurueck_auf_10():
    GebaeudeEinstellungen.laden().save()
    migration.auf_10(django_apps, None)
    assert GebaeudeEinstellungen.laden().warnen_unter == 10
