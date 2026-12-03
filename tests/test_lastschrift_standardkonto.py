"""Lastschriften: Ein Standardkonto für den Einzug lässt sich festlegen; es ist beim Einreichen
jedes Mal vorgewählt. Gewählt werden kann nur ein Konto des eigenen Bankzugangs."""

import datetime as dt

import pytest
from django.urls import reverse

from apps.bank.models import BankEinstellungen, Bankkonto, Bankzugang, Lastschriftlauf
from apps.core.models import TafelEinstellungen

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def modul_an():
    t = TafelEinstellungen.laden()
    t.module = ["bank"]
    t.save()


@pytest.fixture
def konten(admin):
    zugang = Bankzugang.objects.create(benutzer=admin, name="Musterbank", stand="fertig")
    giro = Bankkonto.objects.create(zugang=zugang, aq_id="1", bezeichnung="Girokonto",
                                    iban="DE89370400440532013000")  # fmt: skip
    spar = Bankkonto.objects.create(zugang=zugang, aq_id="2", bezeichnung="Sparkonto",
                                    iban="DE02120300000000202051")  # fmt: skip
    return giro, spar


@pytest.fixture
def seite():
    lauf = Lastschriftlauf.objects.create(faellig_am=dt.date(2027, 1, 4),
                                          glaeubiger_id="DE98ZZZ09999999999")  # fmt: skip
    return reverse("bank:lastschriftlauf", args=[lauf.pk])


def _gewaehlt(html):
    start = html.index('<select name="konto" id="konto"')
    auswahl = html[start : html.index("</select>", start)]
    return [o for o in auswahl.split("<option")[1:] if " selected" in o.split(">")[0]]


def test_ohne_standard_nichts_vorgewaehlt(admin_client, konten, seite):
    html = admin_client.get(seite).content.decode()
    assert _gewaehlt(html) == [] and "Gewähltes Konto als Standard festlegen" in html


def test_standard_festlegen_und_vorwaehlen(admin_client, konten, seite):
    giro, spar = konten
    antwort = admin_client.post(seite, {"aktion": "standard", "konto": spar.pk})
    assert antwort.status_code == 302
    assert BankEinstellungen.laden().lastschrift_konto == spar
    html = admin_client.get(seite).content.decode()
    gewaehlt = _gewaehlt(html)
    assert len(gewaehlt) == 1 and f'value="{spar.pk}"' in gewaehlt[0]
    assert "– Standard" in gewaehlt[0]
    # bleibt auch beim nächsten Lauf vorgewählt
    neu = Lastschriftlauf.objects.create(faellig_am=dt.date(2027, 2, 1),
                                         glaeubiger_id="DE98ZZZ09999999999")  # fmt: skip
    html = admin_client.get(reverse("bank:lastschriftlauf", args=[neu.pk])).content.decode()
    assert f'value="{spar.pk}"' in _gewaehlt(html)[0]


def test_fremdes_konto_nicht_als_standard(admin_client, konten, seite, benutzer_mit_rolle):
    andere = benutzer_mit_rolle("karla", "Büro")
    zugang = Bankzugang.objects.create(benutzer=andere, name="Andere Bank", stand="fertig")
    fremd = Bankkonto.objects.create(zugang=zugang, aq_id="9", bezeichnung="Fremd")
    admin_client.post(seite, {"aktion": "standard", "konto": fremd.pk})
    assert BankEinstellungen.laden().lastschrift_konto is None


def test_geloeschtes_konto_hebt_den_standard_auf(admin_client, konten):
    giro, _ = konten
    e = BankEinstellungen.laden()
    e.lastschrift_konto = giro
    e.save()
    giro.delete()
    assert BankEinstellungen.laden().lastschrift_konto is None
