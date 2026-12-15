"""Filterzeilen am PC und Tablet in einer Zeile: lange Auswahltexte machen das Feld nur so breit
wie nötig (höchstens etwa 11rem), aufgeklappt steht der ganze Text."""

import os

import pytest

pytestmark = pytest.mark.e2e


def _zeilen(seite):
    # obere Kante jedes Felds und der Knöpfe in der Filterzeile
    return seite.eval_on_selector(
        "form.filter-kompakt",
        """f => [...f.children].filter(e => e.offsetParent !== null && e.type !== 'hidden')
                 .map(e => Math.round(e.getBoundingClientRect().top))""",
    )


@pytest.mark.parametrize("breite", [1024, 1180, 1366])
def test_spendenliste_filter_in_einer_zeile(angemeldet, admin, breite):
    seite = angemeldet(admin)
    seite.set_viewport_size({"width": breite, "height": 800})
    seite.goto("/spenden/?bescheinigung=im_zweck")
    ordner = os.environ.get("BINTAFELN_FILTER_BILD")
    if ordner:
        seite.screenshot(
            path=f"{ordner}/spenden_{breite}.png",
            clip={"x": 0, "y": 0, "width": breite, "height": 320},
        )
    oben = _zeilen(seite)
    assert len(oben) >= 6
    assert max(oben) - min(oben) < 30, oben
    # aufgeklappt steht der ganze Text, das Feld selbst bleibt schmal
    breit = seite.eval_on_selector("#bescheinigung", "e => e.getBoundingClientRect().width")
    assert breit <= 11 * 16 + 2
