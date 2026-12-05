"""Reihenfolge per Ziehen in weiteren Listen (ADR 0224): Links und Linkgruppen, Monitor-Infos,
Dienstplan-Aufgaben, Fahrdienst-Touren, Zusatzfelder, Kategorien der Kontoumsätze."""

import datetime as dt

import pytest
from django.urls import reverse

from apps.aufruf.models import AufrufInfo
from apps.ausgabe.models import Ausgabestelle
from apps.bank.models import Kategorie
from apps.core import reihenfolge
from apps.core.models import TafelEinstellungen
from apps.dienstplan.models import Aufgabe, DienstStelle
from apps.fahrdienst.models import Tour
from apps.kunden.models import Zusatzfeld
from apps.links.models import Link, LinkGruppe

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def module_an():
    t = TafelEinstellungen.laden()
    t.module = ["links", "aufruf", "dienstplan", "fahrdienst", "bank"]
    t.save()


def _adresse(kennung):
    return f'data-reihenfolge-adresse="{reverse("core:reihenfolge", args=[kennung])}"'


def test_alle_listen_angemeldet():
    for kennung, modell in (("links.links", Link), ("links.gruppen", LinkGruppe),
                            ("aufruf.infos", AufrufInfo), ("dienstplan.aufgaben", Aufgabe),
                            ("fahrdienst.touren", Tour), ("kunden.zusatzfelder", Zusatzfeld),
                            ("bank.kategorien", Kategorie)):  # fmt: skip
        assert reihenfolge.liste(kennung).modell is modell


def test_links_je_gruppe_und_gruppen(client, admin, anmelden):
    a = LinkGruppe.objects.create(titel="Muster A")
    b = LinkGruppe.objects.create(titel="Muster B")
    assert b.reihenfolge > a.reihenfolge  # neue Gruppe ans Ende, auch bei Vorgabe 100
    eins = Link.objects.create(titel="Eins", adresse="/kunden/", gruppe=a)
    zwei = Link.objects.create(titel="Zwei", adresse="/kunden/", gruppe=a)
    Link.objects.create(titel="Drei", adresse="/kunden/", gruppe=b)
    anmelden(client, admin)
    seite = client.get(reverse("links:liste")).content.decode()
    # je Gruppe eine eigene Liste zum Ordnen, dazu die Gruppen selbst
    assert seite.count(_adresse("links.links")) == 2
    assert _adresse("links.gruppen") in seite
    adresse = reverse("core:reihenfolge", args=["links.links"])
    assert client.post(adresse, {"pk": [zwei.pk, eins.pk]}).status_code == 204
    assert list(a.links.order_by("reihenfolge").values_list("titel", flat=True)) == ["Zwei", "Eins"]
    formular = client.get(reverse("links:link_neu")).content.decode()
    assert 'name="reihenfolge"' not in formular
    assert 'name="reihenfolge"' not in client.get(reverse("links:gruppe_neu")).content.decode()


def test_monitor_infos(client, admin, anmelden):
    info = AufrufInfo.objects.create(titel="Muster-Info", text="Hallo")
    anmelden(client, admin)
    seite = client.get(reverse("aufruf:einstellungen")).content.decode()
    assert _adresse("aufruf.infos") in seite and f'data-pk="{info.pk}"' in seite
    formular = client.get(reverse("aufruf:info", args=[info.pk])).content.decode()
    assert 'name="reihenfolge"' not in formular


def test_dienstplan_aufgaben(client, admin, anmelden):
    stelle = Ausgabestelle.objects.create(name="Muster-Mitte")
    ds = DienstStelle.objects.create(ausgabestelle=stelle, aktiv=True, tage="Fr")
    for nr, name in enumerate(["Kasse", "Obst"], start=1):
        Aufgabe.objects.create(stelle=ds, wochentag="Fr", name=name, reihenfolge=nr,
                               von=dt.time(11), bis=dt.time(15))  # fmt: skip
    anmelden(client, admin)
    url = f"{reverse('dienstplan:stelle', args=[stelle.pk])}?tag=Fr"
    seite = client.get(url).content.decode()
    assert _adresse("dienstplan.aufgaben") in seite
    assert 'name="reihenfolge"' not in seite
    # Eine neue Aufgabe kommt ans Ende ihres Tages
    client.post(url, {"aktion": "aufgabe", "name": "Brot", "von": "11:00", "bis": "15:00"})
    namen = (
        ds.aufgaben.filter(wochentag="Fr").order_by("reihenfolge").values_list("name", flat=True)
    )
    assert list(namen) == ["Kasse", "Obst", "Brot"]


def test_fahrdienst_touren(client, admin, anmelden):
    erste = Tour.objects.create(name="Muster-Nord", plaetze=3)
    zweite = Tour.objects.create(name="Muster-Süd", plaetze=3)
    assert zweite.reihenfolge > erste.reihenfolge
    anmelden(client, admin)
    seite = client.get(reverse("fahrdienst:einstellungen")).content.decode()
    assert _adresse("fahrdienst.touren") in seite
    assert 'name="reihenfolge"' not in client.get(reverse("fahrdienst:tour_neu")).content.decode()


def test_zusatzfelder(client, admin, anmelden):
    anmelden(client, admin)
    seite = client.get(reverse("kunden:einstellungen")).content.decode()
    assert _adresse("kunden.zusatzfelder") in seite
    formular = client.get(reverse("kunden:zusatzfeld_neu")).content.decode()
    assert 'name="reihenfolge"' not in formular


def test_bank_kategorien_in_ihrer_reihenfolge(client, admin, anmelden):
    Kategorie.objects.all().delete()
    b = Kategorie.objects.create(name="Muster B", reihenfolge=20)
    a = Kategorie.objects.create(name="Muster A", reihenfolge=10)
    anmelden(client, admin)
    seite = client.get(reverse("bank:kategorien")).content.decode()
    assert _adresse("bank.kategorien") in seite
    assert seite.index(f'data-pk="{a.pk}"') < seite.index(f'data-pk="{b.pk}"')
    assert 'name="reihenfolge"' not in seite
    adresse = reverse("core:reihenfolge", args=["bank.kategorien"])
    assert client.post(adresse, {"pk": [b.pk, a.pk]}).status_code == 204
    seite = client.get(reverse("bank:kategorien")).content.decode()
    assert seite.index(f'data-pk="{b.pk}"') < seite.index(f'data-pk="{a.pk}"')


def test_bank_kategorien_alphabetisch_ordnen(client, admin, anmelden):
    from apps.bank.models import Kategorie

    Kategorie.objects.all().delete()  # nur die erfundenen
    zebra = Kategorie.objects.create(name="Zebra (Test)", reihenfolge=1)
    oel = Kategorie.objects.create(name="Öl (Test)", reihenfolge=2)
    unter = Kategorie.objects.create(name="Alpha (Test)", ober=zebra, reihenfolge=3)
    apfel = Kategorie.objects.create(name="apfel (Test)", reihenfolge=4)
    mull = Kategorie.objects.create(name="Müll (Test)", reihenfolge=5)
    anmelden(client, admin)
    antwort = client.post(reverse("bank:kategorien"), {"aktion": "alphabetisch"})
    assert antwort.status_code == 302
    # klein wie groß, Umlaute wie ohne; Unterkategorien direkt nach ihrer übergeordneten
    assert list(Kategorie.objects.order_by("reihenfolge")) == [apfel, mull, oel, zebra, unter]
    seite = client.get(reverse("bank:kategorien")).content.decode()
    assert "Alphabetisch ordnen" in seite
