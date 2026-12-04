"""Adresse einer angestellten Person: Abschnitt „Verträge & Zeiten“ mit Weg zu den Verträgen."""

import datetime as dt
from decimal import Decimal as D

from django.urls import reverse

from apps.adressen.models import Adresse
from apps.konten import rollen
from apps.personal.models import Arbeitsvertrag


def _person(django_user_model, name, beschaeftigung):
    konto = django_user_model.objects.create_user(name, first_name="Erika", last_name="Muster")
    konto.beschaeftigung = beschaeftigung
    konto.save()
    a = Adresse.objects.create(art="person", vorname="Erika", nachname="Muster", konto=konto)
    return konto, a


def test_angestellte_mit_vertrag(admin_client, django_user_model):
    konto, a = _person(django_user_model, "erika.m", "fest")
    v = Arbeitsvertrag.objects.create(benutzer=konto, beginn=dt.date(2026, 1, 1),
                                      taetigkeit="Lagerarbeit", wochenstunden=D("20"),
                                      urlaubstage=D("28"))  # fmt: skip
    seite = admin_client.get(reverse("adressen:bearbeiten", args=[a.pk])).content.decode()
    assert "Verträge &amp; Zeiten" in seite
    assert "Lagerarbeit" in seite
    assert reverse("personal:vertrag", args=[konto.pk, v.pk]) in seite
    assert reverse("personal:person", args=[konto.pk]) in seite
    assert reverse("personal:vertrag_neu", args=[konto.pk]) in seite


def test_angestellte_ohne_vertrag_zeigt_hinweis(admin_client, django_user_model):
    konto, a = _person(django_user_model, "erika.o", "fest")
    seite = admin_client.get(reverse("adressen:bearbeiten", args=[a.pk])).content.decode()
    assert "noch kein Arbeitsvertrag eingetragen" in seite
    assert reverse("personal:vertrag_neu", args=[konto.pk]) in seite


def test_ehrenamtliche_ohne_vertrag_ohne_abschnitt(admin_client, django_user_model):
    konto, a = _person(django_user_model, "erika.e", "ehrenamtlich")
    seite = admin_client.get(reverse("adressen:bearbeiten", args=[a.pk])).content.decode()
    assert 'id="vertraege"' not in seite


def test_ohne_recht_kein_abschnitt(client, anmelden, benutzer_mit_rolle, recht_geben,
                                   django_user_model):  # fmt: skip
    recht_geben(rollen.BUERO, "adressen.sehen", "adressen.bearbeiten")
    nutzer = benutzer_mit_rolle("bob", rollen.BUERO)
    assert not rollen.hat_recht(nutzer, "personal.sehen")
    anmelden(client, nutzer)
    konto, a = _person(django_user_model, "erika.r", "fest")
    Arbeitsvertrag.objects.create(benutzer=konto, beginn=dt.date(2026, 1, 1), wochenstunden=D("10"))
    seite = client.get(reverse("adressen:bearbeiten", args=[a.pk])).content.decode()
    assert 'id="vertraege"' not in seite
