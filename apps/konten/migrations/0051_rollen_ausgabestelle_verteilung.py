from django.db import migrations

ALT = "Ausgabe"
VERTEILUNG = "Verteilung"
STELLE = "Ausgabestelle"
# Was am Einlass gebraucht wird: Diese Rechte gehören zur Ausgabestelle, nicht zur Verteilung
EINLASS = ("einlass.", "kasse.", "konto.", "korrekturen.", "sonderaktionen.", "kunden.",
           "aufruf.", "abrechnung.", "angebote.", "listen.")  # fmt: skip
FELDER = ("beschreibung", "zwei_faktor_pflicht", "braucht_belehrung", "braucht_fuehrerschein")


def trennen(apps, schema_editor):
    """Die Rolle „Ausgabe“ meinte zweierlei (ADR 0217): die Konten der Ausgabestellen und die
    Menschen, die Lebensmittel verteilen. Sie heißt jetzt „Verteilung“ und behält ihre Personen;
    die neue Rolle „Ausgabestelle“ bekommt alle bisherigen Rechte und die Konten der
    Ausgabestellen. „Verteilung“ gibt die Rechte für Einlass, Kasse und Kunden ab. Gelöscht wird
    nichts."""
    Group = apps.get_model("auth", "Group")
    Rolle = apps.get_model("konten", "Rolle")
    Benutzer = apps.get_model("konten", "Benutzer")
    gruppe = Group.objects.filter(name=ALT).first()
    if gruppe is None or Group.objects.filter(name=VERTEILUNG).exists():
        return
    gruppe.name = VERTEILUNG
    gruppe.save(update_fields=["name"])
    alt = Rolle.objects.filter(gruppe=gruppe).first()
    stelle, neu = Group.objects.get_or_create(name=STELLE)
    if alt is not None:
        if neu or not Rolle.objects.filter(gruppe=stelle).exists():
            Rolle.objects.create(gruppe=stelle, rechte=list(alt.rechte),
                                 reihenfolge=alt.reihenfolge,
                                 **{f: getattr(alt, f) for f in FELDER})  # fmt: skip
        alt.rechte = [r for r in alt.rechte if not r.startswith(EINLASS)]
        alt.reihenfolge = alt.reihenfolge + 5
        alt.save(update_fields=["rechte", "reihenfolge"])
    for konto in Benutzer.objects.filter(stelle__isnull=False, groups=gruppe):
        konto.groups.remove(gruppe)
        konto.groups.add(stelle)


def zurueck(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    Rolle = apps.get_model("konten", "Rolle")
    Benutzer = apps.get_model("konten", "Benutzer")
    gruppe = Group.objects.filter(name=VERTEILUNG).first()
    if gruppe is None or Group.objects.filter(name=ALT).exists():
        return
    stelle = Group.objects.filter(name=STELLE).first()
    rolle = Rolle.objects.filter(gruppe=gruppe).first()
    if stelle is not None:
        von_stelle = Rolle.objects.filter(gruppe=stelle).first()
        if rolle is not None and von_stelle is not None:
            rolle.rechte = sorted(set(rolle.rechte) | set(von_stelle.rechte))
            rolle.reihenfolge = von_stelle.reihenfolge
            rolle.save(update_fields=["rechte", "reihenfolge"])
        for konto in Benutzer.objects.filter(groups=stelle):
            konto.groups.add(gruppe)
        stelle.delete()
    gruppe.name = ALT
    gruppe.save(update_fields=["name"])


class Migration(migrations.Migration):
    # Erst nach allen Migrationen, die der Rolle „Ausgabe“ Rechte geben – sonst fehlten diese
    # Rechte bei einer neuen Installation.
    dependencies = [
        ("konten", "0050_geburtstag_vormerkung"),
        ("core", "0008_rechte_in_rollen"),
        ("kunden", "0018_ausgabestellen_ausfuehrlich"),
        ("abrechnung", "0002_rechte"),
        ("angebote", "0002_rechte"),
        ("aufruf", "0002_rechte"),
        ("dienstplan", "0002_rechte"),
        ("listen", "0002_rechte"),
    ]

    operations = [migrations.RunPython(trennen, zurueck)]
