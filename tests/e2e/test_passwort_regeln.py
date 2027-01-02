"""Passwort-Bedingungen werden beim Tippen grün – und der Browser urteilt wie der Server."""

from django.contrib.auth import password_validation
from django.core.exceptions import ValidationError
from django.urls import reverse

ART = {
    "password_too_short": "laenge",
    "password_entirely_numeric": "nicht-nur-zahlen",
    "leerzeichen": "leerzeichen",
    "password_too_similar": "aehnlich",
    "password_too_common": "haeufig",
}
EINFACH = {"laenge", "nicht-nur-zahlen", "leerzeichen"}
PROBEN = ["a", "7", "Sonne7!", "1234567890", "qwertyuiop", "QwertyUIOP", "Clara.Beispiel1",
          "beispiel-clara", "clara@example.org", "Vier bunte Wörter", "VierBunteWörter",
          "Regenschirm-42", "😀😀😀😀😀", "x" * 9, "x" * 10]  # fmt: skip


def _offen(seite):
    return set(seite.locator("[data-regel]:not(.erfuellt)").evaluate_all(
        "p => p.map(x => x.dataset.regel)"))  # fmt: skip


def test_wird_gruen_und_urteilt_wie_der_server(angemeldet, admin):
    admin.first_name, admin.last_name, admin.email = "Clara", "Beispiel", "clara@example.org"
    admin.save()
    seite = angemeldet(admin)
    seite.goto(reverse("konten:passwort_aendern"))
    neu, wieder = seite.locator("#id_new_password1"), seite.locator("#id_new_password2")
    assert _offen(seite) == {*ART.values(), "gleich"}  # leer: nichts ist erfüllt
    for probe in PROBEN:
        neu.fill(probe)
        try:
            password_validation.validate_password(probe, admin)
            erwartet = set()
        except ValidationError as fehler:
            erwartet = {ART[f.code] for f in fehler.error_list}
        if erwartet & EINFACH:  # „häufig“ bleibt offen, solange die einfachen nicht erfüllt sind
            erwartet.add("haeufig")
        assert _offen(seite) - {"gleich"} == erwartet, probe
    neu.fill("Regen")
    assert "(noch 5)" in seite.locator("[data-regel=laenge]").inner_text()
    neu.fill("Regenschirm-42")
    wieder.fill("Regenschirm-4")
    assert _offen(seite) == {"gleich"}
    wieder.press_sequentially("2")
    assert _offen(seite) == set()
    neu.press_sequentially("x")  # nachträglich geändert
    assert _offen(seite) == {"gleich"}


def test_ersteinrichtung_vergleicht_mit_dem_benutzernamen(seite):
    seite.goto(reverse("core:einrichtung"))
    seite.locator("#id_password1").fill("Regenschirm1")
    assert "aehnlich" not in _offen(seite)
    seite.locator("#id_username").fill("regenschirm")
    assert "aehnlich" in _offen(seite)
