from urllib.parse import urlparse

from django.db import migrations

ANBIETER = {"gmx.net": "gmx", "web.de": "webde", "mailbox.org": "mailbox", "icloud.com": "icloud",
            "posteo.de": "posteo"}  # fmt: skip


def _anbieter(host):
    domain = ".".join(host.split(".")[-2:])
    return ANBIETER.get(domain, "andere")


def vorwaerts(apps, schema_editor):
    """Bisher stand der Zugang (Server, Benutzer, Passwort) an jedem Kalender (ADR 0250). Jetzt
    ein Zugang je Server und Benutzer (ADR 0251); das verschlüsselte Passwort bleibt, wie es ist."""
    Kalender = apps.get_model("kalender", "Kalender")
    Zugang = apps.get_model("kalender", "Zugang")
    for k in Kalender.objects.exclude(caldav_adresse=""):
        teile = urlparse(k.caldav_adresse)
        server = f"{teile.scheme}://{teile.netloc}"
        zugang, _ = Zugang.objects.get_or_create(
            server=server, benutzer=k.caldav_benutzer,
            defaults={"anbieter": _anbieter(teile.hostname or ""), "passwort": k.caldav_passwort},
        )  # fmt: skip
        k.zugang = zugang
        k.save(update_fields=["zugang"])


def rueckwaerts(apps, schema_editor):
    Kalender = apps.get_model("kalender", "Kalender")
    for k in Kalender.objects.exclude(zugang=None).select_related("zugang"):
        k.caldav_benutzer, k.caldav_passwort = k.zugang.benutzer, k.zugang.passwort
        k.save(update_fields=["caldav_benutzer", "caldav_passwort"])


class Migration(migrations.Migration):
    dependencies = [("kalender", "0003_zugang")]

    operations = [migrations.RunPython(vorwaerts, rueckwaerts)]
