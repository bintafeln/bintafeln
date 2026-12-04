# ruff: noqa: F811 (Fixtures aus test_fahrdienst)
"""Fahrdienst: eine Tour an einem Tag streichen (ADR 0234). Alle Namen sind erfunden."""

import datetime as dt

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core import push
from apps.core.models import PapierkorbEintrag
from apps.fahrdienst import plan, streichung
from apps.fahrdienst.models import Streichung
from tests.test_fahrdienst import MITTWOCH, heute_ist_mittwoch, modul_an, team  # noqa: F401

pytestmark = pytest.mark.django_db
MONTAG = MITTWOCH + dt.timedelta(days=5)  # 16.11.2026
MI_DANACH = MITTWOCH + dt.timedelta(days=7)


@pytest.fixture
def gesendet(monkeypatch):
    liste = []

    def an_benutzer(konten, titel, text, link="", kennung=""):
        liste.append(([k.username for k in konten], titel, text, link))
        return len(konten)

    monkeypatch.setattr(push, "an_benutzer", an_benutzer)
    return liste


def um(tag, stunde):
    return timezone.make_aware(dt.datetime.combine(tag, dt.time(stunde)))


def test_gestrichen_im_plan_niemand_faellt_aus(team, modul_an, heute_ist_mittwoch):
    p, mitte, steele = team
    s = streichung.streichen(mitte, MONTAG, "Feiertag", "bernd")
    assert s is not None and str(s)
    # schon gestrichen: bleibt, wie es ist; an einem Tag ohne Fahrt geht es nicht
    assert streichung.streichen(mitte, MONTAG, "Wetter", "bernd") is None
    assert streichung.streichen(mitte, MONTAG + dt.timedelta(days=5), "Wetter", "x") is None
    zeile = dict(plan.tage([MONTAG])[0][1])
    assert {x.status for x in zeile[mitte]} == {plan.GESTRICHEN}
    assert all(x.streichung == s for x in zeile[mitte])
    assert plan.GESTRICHEN not in {x.status for x in zeile[steele]}
    # wer auf der gestrichenen Tour sitzt, ist an dem Tag frei
    frei = plan.eingesetzt(MONTAG)
    assert p["max"].pk not in frei and p["kai"].pk in frei  # Adressen
    assert streichung.am(mitte, MONTAG) == s


def test_nachrichten_gesammelt_tagsueber_und_am_vortag(team, modul_an, gesendet,
                                                       heute_ist_mittwoch):  # fmt: skip
    p, mitte, steele = team
    streichung.streichen(mitte, MONTAG, "Ausgabestelle geschlossen", "bernd")
    streichung.streichen(mitte, MI_DANACH, "", "bernd")
    streichung.streichen(steele, MITTWOCH + dt.timedelta(days=26), "Wetter", "bernd")  # zu weit
    assert streichung.benachrichtigen(um(MITTWOCH, 22)) == 0  # nachts nicht
    assert streichung.benachrichtigen(um(MITTWOCH, 10)) == 2
    assert sorted(g[0][0] for g in gesendet) == ["jan", "max"]
    wer, titel, text, link = gesendet[0]
    assert titel == "2 Touren gestrichen"
    assert text == ("Achtung, fällt aus: Mitte am Mo 16.11.: Ausgabestelle geschlossen; "
                    "Mitte am Mi 18.11.")  # fmt: skip
    assert link == reverse("fahrdienst:plan") + "?monat=2026-11"
    assert streichung.benachrichtigen(um(MITTWOCH, 11)) == 0  # schon gemeldet
    gesendet.clear()
    sonntag = MONTAG - dt.timedelta(days=1)
    assert streichung.benachrichtigen(um(sonntag, 9)) == 2
    assert {g[1] for g in gesendet} == {"Morgen: Tour gestrichen"}
    assert streichung.benachrichtigen(um(sonntag, 10)) == 0
    # aufgehoben, nachdem es angekündigt war: „Tour fährt doch“
    gesendet.clear()
    streichung.aufheben(Streichung.objects.get(datum=MI_DANACH))
    assert [g[1] for g in gesendet] == ["Tour fährt doch"]
    # erst am Vortag gestrichen: nur eine Nachricht, keine Erinnerung hinterher
    gesendet.clear()
    streichung.streichen(steele, MONTAG, "Wetter", "bernd")
    assert streichung.benachrichtigen(um(sonntag, 11)) == 2
    assert {g[1] for g in gesendet} == {"Tour gestrichen"}
    assert streichung.benachrichtigen(um(sonntag, 12)) == 0


def test_fristen_loeschen_alte_streichungen(team, modul_an, heute_ist_mittwoch):
    _, mitte, _ = team
    streichung.streichen(mitte, MONTAG, "Feiertag", "bernd")
    Streichung.objects.update(datum=dt.date(2020, 1, 6))
    plan.fristen_anwenden()
    assert not Streichung.objects.exists()


def test_seite_streichen_und_aufheben(team, modul_an, heute_ist_mittwoch, admin_client, client,
                                      anmelden, benutzer_mit_rolle):  # fmt: skip
    p, mitte, _ = team
    adresse = reverse("fahrdienst:streichen", args=[f"{MONTAG:%Y-%m-%d}", mitte.pk])
    seite = admin_client.get(adresse).content.decode()
    assert "Ausgabestelle geschlossen" in seite and "Max" in seite
    # ohne gültigen Grund nichts
    admin_client.post(adresse, {"grund": "irgendwas"})
    assert not Streichung.objects.exists()
    antwort = admin_client.post(adresse, {"grund": "Feiertag", "anmerkung": " Brückentag "})
    assert antwort.status_code == 302
    assert Streichung.objects.get().grund == "Feiertag: Brückentag"
    monat = admin_client.get(reverse("fahrdienst:plan") + "?monat=2026-11").content.decode()
    assert "Tour gestrichen" in monat
    assert "Tour gestrichen" in admin_client.get(adresse).content.decode()
    # aufheben: in den Papierkorb
    admin_client.post(adresse, {"aktion": "aufheben"})
    assert not Streichung.objects.exists()
    assert PapierkorbEintrag.objects.filter(art="Gestrichene Tour").exists()
    # falsches Datum oder ein Tag ohne Fahrt
    assert admin_client.get(reverse("fahrdienst:streichen", args=["kein", mitte.pk])
                            ).status_code == 404  # fmt: skip
    samstag = f"{MONTAG + dt.timedelta(days=5):%Y-%m-%d}"
    assert admin_client.get(reverse("fahrdienst:streichen", args=[samstag, mitte.pk])
                            ).status_code == 404  # fmt: skip
    # Fahrer dürfen nicht streichen
    anmelden(client, p["max"].konto)
    assert client.get(adresse).status_code == 403
