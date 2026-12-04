"""Serienbrief-Versände nachträglich ansehen. Alle Daten sind erfunden."""

import datetime as dt

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.core.models import MailEinstellungen
from apps.serienbriefe import versand
from apps.serienbriefe.models import Versand, Vorlage

pytestmark = pytest.mark.django_db


class _Empf:
    def __init__(self, schluessel):
        self.schluessel = schluessel


def _vorlage():
    return Vorlage.objects.create(name="Einladung Sommerfest", betreff="Unser Sommerfest",
                                  text="<p>Liebe {anrede}, wir feiern im Garten.</p>",
                                  fusszeile="<p>Musterbank</p>")  # fmt: skip


def _brief_versand(pdf=b"%PDF-1.4 alle Briefe"):
    return versand.festhalten(_vorlage(), art=Versand.Art.BRIEF, von="anna", auswahl="Mitglieder",
                              empfaenger=[_Empf("a:1"), _Empf("a:2")], pdf=pdf)  # fmt: skip


def test_beispiel_zeigt_den_verschickten_text(admin_client, pdf_text):
    vs = _brief_versand()
    v = Vorlage.objects.get(name="Einladung Sommerfest")
    v.text = "<p>Ganz anderer Text</p>"  # spätere Änderung der Vorlage
    v.save()
    antwort = admin_client.get(reverse("serienbriefe:versand_beispiel", args=[vs.pk]))
    text = pdf_text(antwort)
    assert "wir feiern im Garten" in text and "Erika Beispiel" in text
    assert "Ganz anderer Text" not in text


def test_alle_briefe_verschluesselt_und_protokolliert(admin_client):
    from auditlog.models import LogEntry

    vs = _brief_versand()
    assert vs.datei and vs.anzahl == 2
    antwort = admin_client.get(reverse("serienbriefe:versand_briefe", args=[vs.pk]))
    assert b"".join(antwort.streaming_content if antwort.streaming else [antwort.content]) == (
        b"%PDF-1.4 alle Briefe"
    )
    assert LogEntry.objects.filter(action=LogEntry.Action.ACCESS, object_pk=str(vs.pk)).exists()


def test_liste_mit_links(admin_client):
    vs = _brief_versand()
    alt = Versand.objects.create(von="anna", art=Versand.Art.EMAIL, vorlage="Alt",
                                 betreff="Früher", auswahl="x", anzahl=1)  # fmt: skip
    html = admin_client.get(reverse("serienbriefe:vorlagen")).content.decode()
    assert reverse("serienbriefe:versand_beispiel", args=[vs.pk]) in html
    assert reverse("serienbriefe:versand_briefe", args=[vs.pk]) in html
    assert reverse("serienbriefe:versand_beispiel", args=[alt.pk]) not in html
    assert (
        admin_client.get(reverse("serienbriefe:versand_beispiel", args=[alt.pk])).status_code == 404
    )
    assert (
        admin_client.get(reverse("serienbriefe:versand_briefe", args=[alt.pk])).status_code == 404
    )


def test_frist_loescht_nur_die_briefe():
    vs = _brief_versand()
    Versand.objects.filter(pk=vs.pk).update(am=timezone.now() - dt.timedelta(days=91))
    assert versand.fristen_anwenden() == 1
    vs.refresh_from_db()
    assert vs.datei == "" and vs.text  # Beispiel bleibt


def test_ohne_mailarchiv_keine_briefe():
    e = MailEinstellungen.laden()
    e.archiv_tage = 0
    e.save()
    assert _brief_versand().datei == ""


def test_ohne_recht_nichts(client, benutzer_mit_rolle, anmelden):
    from apps.konten import rollen

    vs = _brief_versand()
    anmelden(client, benutzer_mit_rolle("anton", rollen.AUSGABESTELLE))
    assert client.get(reverse("serienbriefe:versand_briefe", args=[vs.pk])).status_code == 403
