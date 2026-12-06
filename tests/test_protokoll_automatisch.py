"""Was bintafeln von selbst löscht (Löschfristen), steht im Änderungsprotokoll als „automatisch“,
nicht mit der Person, deren Aufruf es ausgelöst hat. Alle Daten sind erfunden."""

import pytest
from auditlog.context import set_actor
from auditlog.models import LogEntry
from django.urls import reverse

from apps.adressen.models import Adresse
from apps.core import automatik

pytestmark = pytest.mark.django_db


def test_automatisch_ohne_person(admin_user):
    with set_actor(admin_user):
        a = Adresse.objects.create(art="person", vorname="Erika", nachname="Musterfrau")
        a_pk = a.pk
        with automatik.automatisch():
            a.delete()
        b = Adresse.objects.create(art="person", vorname="Max", nachname="Mustermann")
    geloescht = LogEntry.objects.get(
        action=LogEntry.Action.DELETE, object_repr__contains="Musterfrau"
    )
    assert geloescht.actor is None and automatik.grund(geloescht) == "Löschfrist"
    # davor und danach wieder die Person
    for pk in (a_pk, b.pk):
        eintrag = LogEntry.objects.get(
            action=LogEntry.Action.CREATE, object_pk=str(pk), content_type__model="adresse"
        )
        assert eintrag.actor == admin_user and automatik.grund(eintrag) is None


def test_startseite_kennzeichnet_fristen(admin_client, admin_user, monkeypatch):
    from apps.core import papierkorb

    def frist():
        Adresse.objects.filter(nachname="Musterfrau").delete()

    monkeypatch.setattr(papierkorb, "fristen_anwenden", frist)
    Adresse.objects.create(art="person", vorname="Erika", nachname="Musterfrau")
    assert admin_client.get(reverse("core:start")).status_code == 200
    geloescht = LogEntry.objects.get(
        action=LogEntry.Action.DELETE, object_repr__contains="Musterfrau"
    )
    assert geloescht.actor is None and automatik.grund(geloescht) == "Löschfrist"
    html = admin_client.get(reverse("core:protokoll")).content.decode()
    assert "automatisch (Löschfrist)" in html
    gefunden = admin_client.get(reverse("core:protokoll"), {"q": "automatisch"}).content.decode()
    assert "Musterfrau" in gefunden
