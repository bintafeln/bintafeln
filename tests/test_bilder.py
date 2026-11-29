"""Hochgeladene Bilder werden verkleinert, damit die Anmeldung schnell lädt."""

import io
from importlib import import_module

import pytest
from django.apps import apps
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image

from apps.core import bilder
from apps.core.models import TafelEinstellungen

pytestmark = pytest.mark.django_db


def foto(breite=4000, hoehe=3000, art="JPEG", modus="RGB") -> bytes:
    """Großes, schlecht komprimierbares Bild (Rauschen) wie ein Handyfoto."""
    bild = Image.effect_noise((breite, hoehe), 40).convert(modus)
    puffer = io.BytesIO()
    bild.save(puffer, art, quality=90)
    return puffer.getvalue()


def test_verkleinern():
    neu = bilder.verkleinern(io.BytesIO(foto(3000, 2000)), 1920)
    bild = Image.open(io.BytesIO(neu.read()))
    assert bild.size == (1920, 1280) and bild.format == "JPEG"
    logo = bilder.verkleinern(io.BytesIO(foto(1200, 600, "PNG", "RGBA")), 800, transparenz=True)
    assert logo.name.endswith(".png") and Image.open(io.BytesIO(logo.read())).size == (800, 400)
    assert bilder.verkleinern(io.BytesIO(b"kein Bild"), 100) is None


def test_hochladen_verkleinert(admin_client):
    gross = foto(3200, 2400)
    datei = SimpleUploadedFile("urlaub.jpg", gross, content_type="image/jpeg")
    admin_client.post(reverse("core:einstellungen"), {"name": "X", "hintergrund_anmeldung": datei,
                                                      "hintergrund_staerke": "20"})  # fmt: skip
    t = TafelEinstellungen.laden()
    assert t.hintergrund_anmeldung.name.endswith(".jpg")
    assert t.hintergrund_anmeldung.size < len(gross) / 2
    assert Image.open(t.hintergrund_anmeldung.path).size == (1920, 1440)


def test_migration_verkleinert_vorhandene():
    t = TafelEinstellungen.laden()
    gross = foto(2600, 1950)
    t.hintergrund.save("alt.jpg", ContentFile(gross), save=True)
    alt = t.hintergrund.name
    t.logo.save("logo.png", ContentFile(foto(300, 100, "PNG")), save=True)  # klein: bleibt
    logo = t.logo.name
    import_module("apps.core.migrations.0014_bilder_verkleinern").verkleinern(apps, None)
    t.refresh_from_db()
    assert t.hintergrund.name != alt and t.hintergrund.size < len(gross) / 2
    assert default_storage.exists(alt)  # Original bleibt erhalten
    assert t.logo.name == logo


def test_uebergrosses_bild_wird_nicht_entpackt(monkeypatch):
    """Ein Bild mit sehr vielen Bildpunkten wird nicht entpackt (sonst füllt eine kleine Datei den
    Arbeitsspeicher); die Datei bleibt dann, wie sie ist."""
    from PIL import Image

    from apps.core import bilder

    puffer = io.BytesIO()
    Image.new("L", (400, 300), 255).save(puffer, "PNG")
    daten = puffer.getvalue()
    monkeypatch.setattr(bilder, "HOECHSTENS_PIXEL", 100_000)
    with pytest.raises(ValueError):
        bilder.zu_gross(Image.open(io.BytesIO(daten)))
    monkeypatch.setattr(Image.Image, "load", lambda *a, **k: pytest.fail("entpackt"))
    assert bilder.foto_verkleinern(daten, "image/png", 100, 80) == daten
    assert bilder.verkleinern(io.BytesIO(daten), 100) is None


def test_besucher_adresse_kommt_vom_proxy(rf):
    """Die Adresse, die der Proxy ermittelt hat (X-Real-IP), geht vor dem, was ein Besucher in
    X-Forwarded-For mitschicken kann."""
    from apps.core import besucher

    anfrage = rf.get("/", HTTP_X_REAL_IP="198.51.100.7", HTTP_X_FORWARDED_FOR="10.0.0.1, 1.2.3.4")
    assert besucher.ip(anfrage) == "198.51.100.7"
    assert besucher.ip(rf.get("/", HTTP_X_FORWARDED_FOR="203.0.113.5, 10.0.0.1")) == "203.0.113.5"
    assert besucher.ip(rf.get("/", REMOTE_ADDR="192.0.2.1")) == "192.0.2.1"
