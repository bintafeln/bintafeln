"""Eigenes Recht für die Schließzeiten der Ausgabestellen (ADR 0238)."""

import datetime as dt
import importlib

import pytest
from django.apps import apps
from django.urls import reverse

from apps.ausgabe.models import Schliesszeit
from apps.konten import rollen
from apps.konten.models import Rolle
from apps.kunden.models import Ausgabestelle

pytestmark = pytest.mark.django_db
RECHT = "einstellungen.schliesszeiten"
LISTE = reverse("kunden:liste", args=["schliesszeiten"])
NEU = reverse("kunden:listeneintrag_neu", args=["schliesszeiten"])
ANDERE = reverse("kunden:liste", args=["einkommensarten"])


@pytest.fixture
def zeit():
    stelle = Ausgabestelle.objects.create(name="Mitte")
    return Schliesszeit.objects.create(ausgabestelle=stelle, von=dt.date(2026, 12, 21),
                                       bis=dt.date(2027, 1, 3),
                                       bezeichnung="Weihnachten")  # fmt: skip


@pytest.fixture
def anton(client, benutzer_mit_rolle, anmelden):
    return anmelden(client, benutzer_mit_rolle("anton", rollen.AUSGABESTELLE))


def test_recht_steht_im_katalog():
    from apps.konten import rechte

    assert RECHT in rechte.ALLE


def test_mit_eigenem_recht_nur_schliesszeiten(anton, recht_geben, zeit):
    recht_geben(rollen.AUSGABESTELLE, RECHT)
    assert anton.get(LISTE).status_code == 200
    assert anton.get(ANDERE).status_code == 403
    bearbeiten = reverse("kunden:listeneintrag", args=["schliesszeiten", zeit.pk])
    anton.post(bearbeiten, {"ausgabestelle": zeit.ausgabestelle_id, "von": "2026-12-22",
                            "bis": "2027-01-03", "bezeichnung": "Weihnachten"})  # fmt: skip
    zeit.refresh_from_db()
    assert str(zeit.von) == "2026-12-22"
    loeschen = reverse("kunden:listeneintrag_loeschen", args=["schliesszeiten", zeit.pk])
    anton.post(loeschen)
    assert not Schliesszeit.objects.exists()
    from apps.core.models import PapierkorbEintrag

    assert PapierkorbEintrag.objects.get().recht == RECHT


def test_listen_recht_allein_reicht_nicht_mehr(anton, recht_geben, zeit):
    recht_geben(rollen.AUSGABESTELLE, "einstellungen.listen")
    assert anton.get(ANDERE).status_code == 200
    assert anton.get(LISTE).status_code == 403
    assert anton.get(NEU).status_code == 403
    bearbeiten = reverse("kunden:listeneintrag", args=["schliesszeiten", zeit.pk])
    assert anton.get(bearbeiten).status_code == 403
    loeschen = reverse("kunden:listeneintrag_loeschen", args=["schliesszeiten", zeit.pk])
    assert anton.post(loeschen).status_code == 403
    assert Schliesszeit.objects.exists()


def test_recht_vor_der_suche_nach_dem_eintrag(anton):
    unbekannt = reverse("kunden:listeneintrag", args=["schliesszeiten", 999999])
    assert anton.get(unbekannt).status_code == 403


def test_menue_folgt_dem_recht(anton, recht_geben):
    assert LISTE not in anton.get("/").content.decode()
    recht_geben(rollen.AUSGABESTELLE, RECHT)
    assert LISTE in anton.get("/").content.decode()


def test_migration_gibt_recht_wer_listen_hat(recht_geben, recht_nehmen):
    migration = importlib.import_module("apps.konten.migrations.0054_recht_schliesszeiten")
    recht_geben(rollen.AUSGABESTELLE, "einstellungen.listen")
    recht_nehmen(rollen.AUSGABESTELLE, RECHT)
    recht_nehmen(rollen.VERTEILUNG, "einstellungen.listen", RECHT)

    def rechte(name):
        return Rolle.objects.get(gruppe__name=name).rechte

    migration.recht_geben(apps, None)
    assert RECHT in rechte(rollen.AUSGABESTELLE) and RECHT not in rechte(rollen.VERTEILUNG)
    migration.recht_nehmen(apps, None)
    assert RECHT not in rechte(rollen.AUSGABESTELLE)
    assert "einstellungen.listen" in rechte(rollen.AUSGABESTELLE)
