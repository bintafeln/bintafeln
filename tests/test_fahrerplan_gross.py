"""Fahrerplan gut lesbar: Namen zwei Stufen größer als früher (.95rem), auch am Handy."""

from pathlib import Path

from django.conf import settings


def test_namen_im_fahrerplan_gross():
    css = (Path(settings.BASE_DIR) / "static/css/bintafeln.css").read_text()
    tabelle = css.split(".fd-plan { ")[1].split("}")[0]
    assert "font-size: 1.2rem" in tabelle
    karte = css.split(".fd-tag .fd-platz { ")[1].split("}")[0]
    assert "font-size: 1.2rem" in karte
    # am Aushang-Monitor bestimmt weiter die Monitorgröße die Schrift
    assert ".aushang-inhalt .fd-plan { min-width: 0; font-size: 1em; }" in css
