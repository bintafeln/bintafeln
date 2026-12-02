"""Die Migrationen bank.0018 (PayPal-Gebühren) und bank.0019 (Fahrgeld) müssen auch mit
vorhandenen Buchungen durchlaufen.

Auf einer leeren Datenbank fällt „cannot CREATE INDEX … pending trigger events“ nicht auf, weil
die Daten-Migration nichts ändert. Dieser Test baut den Stand davor nach, legt erfundene Umsätze
an und migriert vorwärts – wie beim Update einer Tafel, die PayPal und eine Barkasse schon nutzt.

Die Datei heißt mit Absicht wie ``test_umbau_migration.py``: Tests, die das Schema zurück- und
wieder vordrehen, laufen nach ``test_demo.py`` – dessen Test stellt den gemerkten Inhalt der
Datenbank wieder her und verträgt keine neu angelegten Inhaltstypen davor.
"""

import datetime as dt

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

pytestmark = pytest.mark.django_db(transaction=True)


def _migriere(ziele):
    executor = MigrationExecutor(connection)
    executor.migrate(ziele)
    executor.loader.build_graph()


def _ziele(bank):
    blaetter = MigrationExecutor(connection).loader.graph.leaf_nodes()
    return [(app, bank if app == "bank" else name) for app, name in blaetter]


def test_migration_mit_vorhandenen_buchungen():
    try:
        _mit_vorhandenen_buchungen()
    finally:
        # Schema in jedem Fall wieder auf den neuesten Stand bringen (sonst stören Folgetests).
        _migriere(MigrationExecutor(connection).loader.graph.leaf_nodes())


def _mit_vorhandenen_buchungen():
    vorher = _ziele("0017_paypal_rest")
    _migriere(vorher)
    apps = MigrationExecutor(connection).loader.project_state(vorher).apps
    Benutzer = apps.get_model("konten", "Benutzer")
    Bankzugang = apps.get_model("bank", "Bankzugang")
    Bankkonto = apps.get_model("bank", "Bankkonto")
    Umsatz = apps.get_model("bank", "Umsatz")

    wer = Benutzer.objects.create(username="kasse-muster")
    zugang = Bankzugang.objects.create(benutzer=wer, art="paypal", name="PayPal",
                                       anmeldename="erfundene-client-id")  # fmt: skip
    paypal = Bankkonto.objects.create(zugang=zugang, bezeichnung="PayPal")
    kasse = Bankkonto.objects.create(bezeichnung="Barkasse")
    tag = dt.date(2026, 11, 30)
    zahlung = Umsatz.objects.create(konto=paypal, datum=tag, betrag="50.00", schluessel="z1",
                                    name="Erika Muster", zweck="Spende PayPal 4711")  # fmt: skip
    gebuehr = Umsatz.objects.create(konto=paypal, datum=tag, betrag="-1.24", schluessel="g1",
                                    zweck="Gebühr zu PayPal 4711")  # fmt: skip
    fahrt = Umsatz.objects.create(konto=kasse, datum=tag, betrag="-12.00", schluessel="f1",
                                  name="Max Beispiel", zweck="Fahrgeld November")  # fmt: skip

    _migriere(MigrationExecutor(connection).loader.graph.leaf_nodes())

    from apps.bank import models

    gebuehr = models.Umsatz.objects.get(pk=gebuehr.pk)
    assert gebuehr.gebuehr_zu_id == zahlung.pk
    assert gebuehr.kategorie.kennung == "paypal_gebuehr"
    assert gebuehr.kategorie.ober.name == "Bankgebühren"
    assert models.Umsatz.objects.get(pk=fahrt.pk).kategorie.name == "Fahrgeld"
    assert models.Bankkonto.objects.get(pk=kasse.pk).standard_kategorie.name == "Fahrgeld"
    assert models.Bankkonto.objects.get(pk=paypal.pk).standard_kategorie is None
