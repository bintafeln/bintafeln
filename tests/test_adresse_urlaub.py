"""Adresse einer festangestellten Person: Kachel „Urlaub“ mit Eintragen (erfundene Daten)."""

import datetime as dt
from decimal import Decimal as D

import pytest
from django.urls import reverse

from apps.adressen.models import Adresse
from apps.konten import rollen
from apps.personal.models import Abwesenheit, Arbeitsvertrag

pytestmark = pytest.mark.django_db
HEUTE = dt.date.today()


def _person(django_user_model, name, beschaeftigung="fest"):
    konto = django_user_model.objects.create_user(name, first_name="Erika", last_name="Muster")
    konto.beschaeftigung = beschaeftigung
    konto.save()
    a = Adresse.objects.create(art="person", vorname="Erika", nachname="Muster", konto=konto)
    return konto, a


def test_kachel_zeigt_urlaube_und_stand(admin_client, django_user_model):
    konto, a = _person(django_user_model, "erika.u")
    Arbeitsvertrag.objects.create(benutzer=konto, beginn=dt.date(HEUTE.year, 1, 1),
                                  wochenstunden=D("40"), urlaubstage=D("30"))  # fmt: skip
    kommend = HEUTE + dt.timedelta(days=30)
    Abwesenheit.objects.create(benutzer=konto, von=kommend, bis=kommend, bemerkung="Umzug")
    for tage in (40, 80, 120, 160):  # vier vergangene, gezeigt werden die letzten drei
        tag = HEUTE - dt.timedelta(days=tage)
        Abwesenheit.objects.create(benutzer=konto, von=tag, bis=tag, tage=D("1"))
    Abwesenheit.objects.create(benutzer=konto, art=Abwesenheit.Art.KRANK, von=HEUTE, bis=HEUTE)
    antwort = admin_client.get(reverse("adressen:adresse", args=[a.pk]))
    kachel = antwort.context["urlaub"]
    assert [u.von for u in kachel["kommende"]] == [kommend]
    assert len(kachel["letzte"]) == 3
    assert kachel["letzte"][0].von == HEUTE - dt.timedelta(days=40)
    seite = antwort.content.decode()
    assert 'id="urlaub"' in seite and "Umzug" in seite and "Resturlaub" in seite
    assert reverse("personal:urlaub_eintragen", args=[a.pk]) in seite


def test_urlaub_auf_der_adresse_eintragen(admin_client, django_user_model):
    konto, a = _person(django_user_model, "erika.e")
    von = HEUTE + dt.timedelta(days=10)
    antwort = admin_client.post(reverse("personal:urlaub_eintragen", args=[a.pk]), {
        "von": von.isoformat(), "bis": (von + dt.timedelta(days=4)).isoformat(),
        "bemerkung": "Familie",
    })  # fmt: skip
    assert antwort.status_code == 302
    assert antwort["Location"] == reverse("adressen:adresse", args=[a.pk]) + "#urlaub"
    u = Abwesenheit.objects.get(benutzer=konto)
    assert u.art == Abwesenheit.Art.URLAUB and u.bemerkung == "Familie"
    # Ende vor Beginn: nichts gespeichert
    vorher = (von - dt.timedelta(days=1)).isoformat()
    admin_client.post(reverse("personal:urlaub_eintragen", args=[a.pk]),
                      {"von": von.isoformat(), "bis": vorher})  # fmt: skip
    assert Abwesenheit.objects.count() == 1


def test_nur_bei_festangestellten(admin_client, django_user_model):
    _, a = _person(django_user_model, "erika.h", "ehrenamtlich")
    assert admin_client.get(reverse("adressen:adresse", args=[a.pk])).context["urlaub"] is None
    antwort = admin_client.post(reverse("personal:urlaub_eintragen", args=[a.pk]),
                                {"von": HEUTE.isoformat(), "bis": HEUTE.isoformat()})  # fmt: skip
    assert antwort.status_code == 404


def test_nur_mit_recht_personal(client, benutzer_mit_rolle, anmelden, django_user_model):
    from apps.konten.models import Rolle

    _, a = _person(django_user_model, "erika.r")
    rolle = Rolle.objects.get(gruppe__name=rollen.BUERO)
    rolle.rechte = sorted(set(rolle.rechte) - {"personal.sehen"} | {"adressen.sehen"})
    rolle.save()
    anmelden(client, benutzer_mit_rolle("berta", rollen.BUERO))
    seite = client.get(reverse("adressen:adresse", args=[a.pk]))
    assert seite.status_code == 200 and 'id="urlaub"' not in seite.content.decode()
    antwort = client.post(reverse("personal:urlaub_eintragen", args=[a.pk]),
                          {"von": HEUTE.isoformat(), "bis": HEUTE.isoformat()})  # fmt: skip
    assert antwort.status_code == 403
