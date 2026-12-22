"""Dankesbriefe: erst die Vorschau des fertigen Briefs, dann erstellen."""

import datetime as dt
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.adressen.models import Adresse
from apps.serienbriefe.models import Vorlage
from apps.spenden.models import Spende

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.e2e]


def test_dankesbrief_erst_ansehen_dann_erstellen(angemeldet, admin):
    """Vor dem Erstellen steht die Vorschau des fertigen Briefs zum Durchblättern; „Zurück zur
    Liste“ behält die Haken. Daten erfunden."""
    jahr = dt.date.today().year
    Vorlage.objects.create(
        name="Dank",
        betreff="Danke für Ihre Spende",
        text="<p>{anrede}</p><p>vielen Dank für {anzahl_spenden} Spende(n).</p>",
    )
    for n in ("Beispiel", "Muster"):
        a = Adresse.objects.create(art="person", anrede="Frau", vorname="Erika", nachname=n,
                                   strasse="Weg 1", plz="12345", ort="Musterstadt")  # fmt: skip
        Spende.objects.create(adresse=a, datum=dt.date(jahr, 2, 1), betrag=Decimal("50"))
    seite = angemeldet(admin)
    seite.goto(reverse("spenden:dank"))
    seite.locator("#id_vorlage").select_option(label="Dank")
    seite.get_by_label("Zuwendungsbestätigungen aus bintafeln beilegen").uncheck()
    seite.get_by_role("button", name="Vorschau").click()
    seite.locator("#dank-tabelle thead input[type=checkbox]").check()
    seite.get_by_role("button", name="Angehakte Briefe ansehen").click()
    seite.get_by_text("1 von 2").wait_for()
    seite.get_by_role("button", name="Nächster →").click()
    seite.get_by_text("2 von 2").wait_for()
    assert seite.locator(".versand-seite-bild img").count() >= 1
    seite.get_by_role("button", name="← Zurück zur Liste").click()
    assert seite.locator("#dank-tabelle tbody input:checked").count() == 2
