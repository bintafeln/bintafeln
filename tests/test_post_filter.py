"""„Post von uns“: eine Seite für die Post an die Ausgabestellen, mit Filter und Sortierung
(ADR 0226). Alle Daten sind erfunden."""

import datetime as dt

import pytest
from django.test import Client
from django.urls import reverse
from django.utils import timezone

from apps.konten import rollen
from apps.kunden import an_verwaltung, eulenpost
from apps.kunden.models import Ausgabestelle, Rundschreiben

pytestmark = pytest.mark.django_db
SEITE = reverse("kunden:postfach")


@pytest.fixture
def post(admin, benutzer_mit_rolle, anmelden):
    mitte = Ausgabestelle.objects.create(name="Mitte")
    nord = Ausgabestelle.objects.create(name="Nord")
    anton = benutzer_mit_rolle("anton", rollen.AUSGABESTELLE)
    anton.ausgabestellen.set([mitte])
    jetzt = timezone.now()
    a = eulenpost.schreiben([mitte, nord], admin, "Kühlware", "Morgen keine Kühlware.", True)
    b = eulenpost.schreiben([nord], admin, "Brot", "Brot kommt später.")
    c = eulenpost.schreiben([mitte], admin, "Ausweise", "Bitte Ausweise prüfen.")
    for r, tage in ((a, 3), (b, 2), (c, 1)):
        Rundschreiben.objects.filter(pk=r.pk).update(erstellt_am=jetzt - dt.timedelta(days=tage))
    eulenpost.gelesen(a.empfaenge.get(stelle=mitte), anton)
    eulenpost.antworten(c.empfaenge.get(stelle=mitte), anton, "Erledigen wir am Montag.")
    return anmelden(Client(), anton), mitte, nord, a, b, c


def _betreffe(liste):
    return [getattr(x, "rundschreiben", x).betreff for x in liste]


def test_filter_und_sortierung_fuer_die_verwaltung(post):
    _, mitte, nord, *_ = post
    F = eulenpost.Filter.aus
    assert _betreffe(eulenpost.gesendet()) == ["Ausweise", "Brot", "Kühlware"]
    assert _betreffe(eulenpost.gesendet(F({"sort": "alt"}))) == ["Kühlware", "Brot", "Ausweise"]
    assert _betreffe(eulenpost.gesendet(F({"sort": "betreff"}))) == ["Ausweise", "Brot",
                                                                      "Kühlware"]  # fmt: skip
    assert _betreffe(eulenpost.gesendet(F({"stelle": str(mitte.pk)}))) == ["Ausweise", "Kühlware"]
    assert _betreffe(eulenpost.gesendet(F({"wichtig": "1"}))) == ["Kühlware"]
    # Kühlware hat Nord noch nicht gelesen; bei Mitte ist sie gelesen
    assert _betreffe(eulenpost.gesendet(F({"stand": "ungelesen"}))) == ["Brot", "Kühlware"]
    nur_mitte = {"stelle": str(mitte.pk)}
    assert _betreffe(eulenpost.gesendet(F({**nur_mitte, "stand": "gelesen"}))) == [
        "Ausweise", "Kühlware"]  # fmt: skip
    assert _betreffe(eulenpost.gesendet(F({"stand": "gelesen"}))) == ["Ausweise"]
    assert _betreffe(eulenpost.gesendet(F({"stand": "antwort"}))) == ["Ausweise"]
    assert _betreffe(eulenpost.gesendet(F({"stand": "offen"}))) == ["Ausweise"]
    assert _betreffe(eulenpost.gesendet(F({"stelle": str(nord.pk), "stand": "antwort"}))) == []
    an_verwaltung.umschalten(an_verwaltung.eingang()[0][0], post[3].benutzer)
    assert _betreffe(eulenpost.gesendet(F({"stand": "offen"}))) == []
    # Suche auch in den Antworten
    assert _betreffe(eulenpost.gesendet(F({"q": "montag"}))) == ["Ausweise"]
    assert _betreffe(eulenpost.gesendet(F({"q": "brot"}))) == ["Brot"]
    # Unsinnige Angaben fallen auf die Vorgabe zurück
    f = F({"stand": "x", "sort": "y", "stelle": "abc"})
    assert (f.stand, f.sort, f.stelle, f.aktiv) == ("", "neu", "", False)


def test_filter_fuer_die_ausgabestelle(post):
    _, mitte, *_ = post
    F = eulenpost.Filter.aus
    assert _betreffe(eulenpost.postfach(mitte)) == ["Ausweise", "Kühlware"]
    assert _betreffe(eulenpost.postfach(mitte, F({"sort": "alt"}))) == ["Kühlware", "Ausweise"]
    beide = ["Ausweise", "Kühlware"]
    assert _betreffe(eulenpost.postfach(mitte, F({"sort": "betreff"}))) == beide
    assert _betreffe(eulenpost.postfach(mitte, F({"stand": "gelesen"}))) == beide
    assert _betreffe(eulenpost.postfach(mitte, F({"stand": "ungelesen"}))) == []
    assert _betreffe(eulenpost.postfach(mitte, F({"stand": "antwort"}))) == ["Ausweise"]
    assert _betreffe(eulenpost.postfach(mitte, F({"stand": "offen"}))) == ["Ausweise"]
    assert _betreffe(eulenpost.postfach(mitte, F({"wichtig": "1"}))) == ["Kühlware"]
    assert _betreffe(eulenpost.postfach(mitte, F({"q": "kühl"}))) == ["Kühlware"]


def test_eine_seite_je_sicht(post, admin, admin_client):
    c, mitte, nord, a, *_ = post
    verwaltung = admin_client.get(SEITE).content.decode()
    assert "<h1>" in verwaltung and "Post von uns" in verwaltung
    assert "Neue Post schreiben" in verwaltung and 'name="stelle"' in verwaltung
    assert "Antwort von Mitte" in verwaltung
    gefiltert = admin_client.get(SEITE, {"stelle": nord.pk, "stand": "ungelesen"}).content.decode()
    assert "Brot kommt später." in gefiltert and "Bitte Ausweise prüfen." not in gefiltert
    assert "Zurücksetzen" in gefiltert
    leer = admin_client.get(SEITE, {"q": "gibt es nicht"}).content.decode()
    assert "Keine Post zu diesem Filter." in leer
    # Die Ausgabestelle sieht ihre Post, ohne Auswahl der Ausgabestelle und ohne Schreiben
    stelle = c.get(SEITE, {"sort": "alt"}).content.decode()
    assert "Post der Verwaltung" in stelle and 'name="stelle"' not in stelle
    assert "Neue Post schreiben" not in stelle and "Brot kommt später." not in stelle
    assert stelle.index("Morgen keine Kühlware.") < stelle.index("Bitte Ausweise prüfen.")
    # Die frühere Adresse führt auf die eine Seite
    assert admin_client.get(reverse("kunden:post_schreiben")).url == SEITE


def test_verwaltung_liest_fuer_die_gewaehlte_stelle(post, admin, admin_client):
    _, mitte, nord, a, b, _ = post
    admin.gewaehlte_stelle = nord
    admin.save()
    seite = admin_client.get(SEITE).content.decode()
    empfang = b.empfaenge.get(stelle=nord)
    assert f'id="post-{empfang.pk}"' in seite and "✓ Gelesen (Nord)" in seite
    assert "Antwort an die Verwaltung (als Nord)" in seite
    admin_client.post(reverse("kunden:post_gelesen", args=[empfang.pk]))
    empfang.refresh_from_db()
    assert empfang.gelesen_am
