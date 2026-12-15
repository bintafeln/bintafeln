"""Name des erzeugten Serienbrief-PDFs: Person und Jahr (erfundene Namen)."""

from types import SimpleNamespace

from apps.core.pdf import pdf_antwort
from apps.serienbriefe import empfaenger as emp
from apps.serienbriefe.views import _dateiname

VORLAGE = SimpleNamespace(name="Dank für Spenden")


def _e(schluessel, name):
    return emp.Empfaenger(schluessel, name, [])


def test_ein_empfaenger_heisst_nach_der_person():
    assert _dateiname([_e("a:1", "Jörg Müller")], VORLAGE, 2026) == "Jörg Müller 2026.pdf"
    assert _dateiname([_e("a:2", 'Probe/Söhne: "GmbH"')], VORLAGE, 2026) == (
        "Probe Söhne GmbH 2026.pdf"
    )


def test_mehrere_oder_ohne_empfaenger_heissen_nach_der_vorlage():
    zwei = [_e("a:1", "Erika Beispiel"), _e("a:2", "Max Probe")]
    assert _dateiname(zwei, VORLAGE, 2026) == "Dank für Spenden 2026.pdf"
    assert _dateiname(emp.ohne_empfaenger(1), VORLAGE, 2025) == "Dank für Spenden 2025.pdf"


def test_umlaute_im_namen_der_datei():
    kopf = pdf_antwort(b"%PDF", "Jörg Müller 2026.pdf")["Content-Disposition"]
    assert kopf.isascii()
    assert 'filename="Jorg Muller 2026.pdf"' in kopf
    assert "filename*=UTF-8''J%C3%B6rg%20M%C3%BCller%202026.pdf" in kopf
    assert pdf_antwort(b"%PDF", "a.pdf")["Content-Disposition"] == 'inline; filename="a.pdf"'
