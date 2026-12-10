"""Rollen „Ausgabestelle“ und „Verteilung“ statt „Ausgabe“ (ADR 0217): Die Umstellung muss bei
einer Tafel mit vorhandenen Rollen, Konten und eigenen Rechten stimmen. Alle Daten sind erfunden."""

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

VORHER = {
    "konten": "0050_geburtstag_vormerkung",
    "dienstplan": "0005_rollen_fuer_dienstplan",
    "kalender": "0006_mein_kalender",  # 0007 braucht die neueren Rollen
}


def _migriere(ziele):
    executor = MigrationExecutor(connection)
    executor.migrate(ziele)
    executor.loader.build_graph()


def _ziele(ersetzungen):
    blaetter = MigrationExecutor(connection).loader.graph.leaf_nodes()
    return [(app, ersetzungen.get(app, name)) for app, name in blaetter]


@pytest.mark.django_db(transaction=True)
def test_umstellung_einer_bestehenden_tafel():
    try:
        _umstellung()
    finally:
        _migriere(MigrationExecutor(connection).loader.graph.leaf_nodes())


def _umstellung():
    vorher = _ziele(VORHER)
    _migriere(vorher)
    apps = MigrationExecutor(connection).loader.project_state(vorher).apps
    Group = apps.get_model("auth", "Group")
    Rolle = apps.get_model("konten", "Rolle")
    Benutzer = apps.get_model("konten", "Benutzer")
    Stelle = apps.get_model("kunden", "Ausgabestelle")
    Plan = apps.get_model("dienstplan", "DienstplanEinstellungen")
    Group.objects.filter(name__in=["Ausgabe", "Verteilung", "Ausgabestelle"]).delete()
    ausgabe = Group.objects.create(name="Ausgabe")
    # eine Tafel mit eigenen Rechten: ein Recht mehr als die Vorgabe, eines aus einem Modul
    eigene = ["einlass.nutzen", "kasse.sehen", "kunden.liste", "kunden.kontakt",
              "aufruf.steuern", "dienstplan.sehen", "mitarbeitende.geburtstage"]  # fmt: skip
    Rolle.objects.create(gruppe=ausgabe, rechte=eigene, reihenfolge=20,
                         zwei_faktor_pflicht=False, braucht_belehrung=True)  # fmt: skip
    mitte = Stelle.objects.create(name="Mitte")
    tablet = Benutzer.objects.create(username="ausgabestelle-mitte", stelle=mitte)
    helferin = Benutzer.objects.create(username="vera")
    tablet.groups.add(ausgabe)
    helferin.groups.add(ausgabe)
    Plan.objects.all().delete()
    Plan.objects.create(rollen=["Ausgabe", "Büro"])

    _migriere(MigrationExecutor(connection).loader.graph.leaf_nodes())

    from django.contrib.auth.models import Group as G

    from apps.dienstplan.models import DienstplanEinstellungen
    from apps.konten.models import Benutzer as B

    assert not G.objects.filter(name="Ausgabe").exists()
    stelle, verteilung = G.objects.get(name="Ausgabestelle"), G.objects.get(name="Verteilung")
    # die Ausgabestelle kann alles wie vorher, mit denselben Pflichten
    # (dazu „Formulare drucken“ aus konten/0058)
    assert stelle.rolle.rechte == [*eigene, "formulare.drucken"]
    assert not stelle.rolle.zwei_faktor_pflicht and stelle.rolle.braucht_belehrung
    # die Verteilung gibt Einlass, Kasse, Kunden und Aufruf ab
    # (dazu „Mein Kalender“ aus kalender/0007, das jede Rolle von Personen bekommt,
    # und „Formulare drucken“ aus konten/0058)
    assert verteilung.rolle.rechte == [
        "dienstplan.sehen", "mitarbeitende.geburtstage", "kalender.mein", "formulare.drucken"
    ]  # fmt: skip
    assert stelle.rolle.reihenfolge < verteilung.rolle.reihenfolge
    # das Konto der Ausgabestelle wechselt, die Helferin bleibt in der Verteilung
    assert list(B.objects.get(username="ausgabestelle-mitte").groups.all()) == [stelle]
    assert list(B.objects.get(username="vera").groups.all()) == [verteilung]
    assert DienstplanEinstellungen.objects.get().rollen == ["Verteilung", "Büro"]

    # und zurück (älteres Update): wieder eine Rolle „Ausgabe“ mit allen Rechten und allen Konten
    _migriere(vorher)
    Group = (
        MigrationExecutor(connection).loader.project_state(vorher).apps.get_model("auth", "Group")
    )
    assert not Group.objects.filter(name__in=["Verteilung", "Ausgabestelle"]).exists()
    # Modelle im alten Stand: Spätere Felder am Benutzer gibt es dort noch nicht
    alt = Group.objects.get(name="Ausgabe")
    assert set(alt.rolle.rechte) == set(eigene)
    assert {b.username for b in alt.user_set.all()} == {"ausgabestelle-mitte", "vera"}
    G.objects.filter(name="Ausgabe").delete()


@pytest.mark.django_db
def test_vorgaben_der_beiden_rollen(benutzer_mit_rolle):
    from apps.konten import rechte, rollen

    stelle = benutzer_mit_rolle("anton", rollen.AUSGABESTELLE)
    vera = benutzer_mit_rolle("vera", rollen.VERTEILUNG)
    assert rollen.hat_recht(stelle, "einlass.nutzen") and rollen.hat_recht(stelle, "kasse.sehen")
    assert not rollen.hat_recht(vera, "einlass.nutzen")
    assert not rollen.hat_recht(vera, "kunden.liste")
    assert "dienstplan.sehen" in rechte.VORGABEN["Verteilung"]
    assert "Ausgabe" not in rechte.VORGABEN and "Ausgabe" not in rollen.MITGELIEFERT


@pytest.mark.django_db
def test_konto_der_ausgabestelle_bekommt_rolle_ausgabestelle(admin_client):
    from django.urls import reverse

    from apps.konten.models import Benutzer
    from apps.kunden.models import Ausgabestelle

    mitte = Ausgabestelle.objects.create(name="Mitte")
    daten = {"passwort1": "tablet-mitte", "passwort2": "tablet-mitte"}
    admin_client.post(reverse("konten:stelle", args=[mitte.pk]), daten)
    konto = Benutzer.objects.get(stelle=mitte)
    assert [g.name for g in konto.groups.all()] == ["Ausgabestelle"]
