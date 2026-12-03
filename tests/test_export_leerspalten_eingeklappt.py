"""„Herunterladen“ in den Listen: CSV, PDF und „Per E-Mail“ stehen für sich; die selten gebrauchten
leeren Spalten fürs PDF sind eingeklappt und klappen nur auf, wenn sie gewählt sind."""

import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db


def test_leerspalten_sind_eingeklappt(admin_client):
    seite = admin_client.get(reverse("kunden:uebersicht")).content.decode()
    assert "Als PDF" in seite and "Per E-Mail" in seite
    block = seite.split('<details class="export-mehr"', 1)[1].split("</details>", 1)[0]
    assert not block.startswith(" open") and 'name="leer"' in block
    assert "PDF mit leeren Spalten zum Eintragen" in block
    # die Felder stehen nach dem Mailversand, nicht mehr zwischen den Knöpfen
    assert seite.index("Per E-Mail</button>") < seite.index('class="export-mehr"')
