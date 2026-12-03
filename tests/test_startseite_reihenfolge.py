"""Startseite: Meldungen der Module (z. B. „Fenster offen“) stehen über den Link-Kacheln."""

from dataclasses import replace

import pytest
from django.urls import reverse

from apps.core import module
from apps.core.models import TafelEinstellungen
from apps.links.models import Link

pytestmark = pytest.mark.django_db


def test_link_kacheln_stehen_unter_den_meldungen(admin_client, monkeypatch):
    t = TafelEinstellungen.laden()
    t.module = ["links", "wetter"]
    t.save()
    Link.objects.create(titel="Monitor", adresse="https://example.org/")
    # ein Modul, das in der Liste NACH den Links steht, meldet etwas
    echte = module.alle()
    wetter = next(m for m in echte if m.kennung == "wetter")
    nach_links = replace(wetter, startseite=lambda request: '<p id="probe-meldung">offen</p>')
    liste = [m for m in echte if m.kennung != "wetter"] + [nach_links]
    assert [m.kennung for m in liste].index("links") < len(liste) - 1
    monkeypatch.setattr(module, "alle", lambda: liste)
    seite = admin_client.get(reverse("core:start")).content.decode()
    assert "probe-meldung" in seite and "link-kachel" in seite
    assert seite.index("probe-meldung") < seite.index("link-kachel")
