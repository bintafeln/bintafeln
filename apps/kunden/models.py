"""Kundenstamm (Modul 2). Fachliche Grundlage: docs/fachkonzept.md, Import: docs/importformat.md."""

import calendar
import datetime as dt
import uuid

from auditlog.context import disable_auditlog
from auditlog.registry import auditlog
from django.conf import settings
from django.contrib.postgres.indexes import GinIndex
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.utils import timezone

from apps.core import privatdateien
from apps.core.auswahl import (
    ABWESENHEIT_GRUENDE,
    FESTE_ANLIEGEN,
    GRUPPENFARBEN,
    KRANK_GRUENDE,
    NACHRICHT_ANLIEGEN,
    WLAN,
)
from apps.kunden import namen, werte


class KundenEinstellungen(models.Model):
    """Einstellungen des Kundenstamms je Tafel (Singleton)."""

    EINZIGE_ID = 1

    telefon_erfassen = models.BooleanField("Telefon erfassen", default=True)
    email_erfassen = models.BooleanField("E-Mail erfassen", default=True)
    staatsangehoerigkeit_erfassen = models.BooleanField(
        "Staatsangehörigkeit erfassen", default=True
    )
    familienstand_erfassen = models.BooleanField("Familienstand erfassen", default=True)
    bemerkungen_importieren = models.BooleanField(
        "Interne Anmerkungen importieren",
        default=False,
        help_text="Freitext enthält oft Sensibles. Nur einschalten, wenn er gebraucht wird.",
    )
    kind_bis_alter = models.PositiveSmallIntegerField(
        "Kind bis unter … Jahren",
        default=18,
        help_text="Personen unter diesem Alter zählen als Kind.",
    )
    abholungen_aufbewahren_jahre = models.PositiveSmallIntegerField(
        "Abholungen und Ausnahmen aufbewahren (Jahre)",
        default=3,
        validators=[MinValueValidator(1), MaxValueValidator(10)],
        help_text="Ältere werden nicht importiert und automatisch gelöscht.",
    )
    export_felder = models.JSONField(
        "Spalten der Kundenliste und des Exports", default=list, blank=True,
        help_text="Leer = Kundennummer, Name, Kundengruppe, Ausgabetage, Uhrzeit, Personen, "
        "Status, Ausweis, letzter Besuch.",
    )  # fmt: skip
    historie_aufbewahren_jahre = models.PositiveSmallIntegerField(
        "Historie aufbewahren (Jahre)",
        default=3,
        validators=[MinValueValidator(1), MaxValueValidator(10)],
        help_text="Ältere Einträge der Historie werden automatisch gelöscht.",
    )
    selbst_gefuehrt = models.BooleanField(
        "Kundenstamm wird in bintafeln selbst geführt", default=False,
        help_text="Einschalten, sobald die Tafel die Kundendaten übernommen hat und nicht mehr aus "
        "einem Altsystem importiert. Dann verschwinden die Hinweise auf den Import, und der "
        "Kundenstamm-Import wird gesperrt, damit nichts versehentlich überschrieben wird.",
    )  # fmt: skip
    gruppe_behalten = models.BooleanField(
        "Kunden ohne gültigen Ausweis in der Kundengruppe lassen", default=False,
        help_text="Aus: Wer pausiert, gesperrt oder beendet ist oder keinen gültigen Ausweis mehr "
        "hat, fällt sofort aus der Kundengruppe, damit das Maximum der Gruppe stimmt.",
    )  # fmt: skip
    status_nach_ausweis = models.BooleanField(
        "Kunden mit abgelaufenem Ausweis auf „pausiert“ setzen", default=False,
        help_text="An: Läuft ein Ausweis ab, steht der Kunde ab dem nächsten Tag von selbst auf "
        "„pausiert“; wird der Ausweis verlängert, ist er wieder „aktiv“. Wer eine laufende Sperre "
        "eingetragen hat, steht auf „gesperrt“ – das geht vor. Wer von Hand pausiert, gesperrt, "
        "beendet oder als verstorben eingetragen ist, bleibt, wie er ist. Kunden ohne "
        "eingetragenes Ablaufdatum bleiben aktiv. Beim Einschalten werden alle betroffenen "
        "Kunden sofort umgestellt.",
    )  # fmt: skip
    verstorben_loeschen_monate = models.PositiveSmallIntegerField(
        "Verstorbene Kunden löschen nach (Monaten)", default=3,
        validators=[MaxValueValidator(120)],
        help_text="Kunden mit dem Status „verstorben“ wandern so viele Monate danach von selbst "
        "in den Papierkorb (von dort wiederherstellbar, bis er geleert wird). 0 = nie automatisch.",
    )  # fmt: skip
    herausnehmen_nach_tagen = models.PositiveSmallIntegerField(
        "Lange nicht gekommen: nach (Tagen) ohne Abholung", default=56,
        validators=[MaxValueValidator(3650)],
        help_text="Ab so vielen Tagen ohne Abholung (oder wenn noch nie abgeholt wurde) gilt ein "
        "Kunde als lange nicht gekommen: Auf seiner Seite erscheint dann der Knopf „Kunden "
        "herausnehmen“, und die Liste „Lange nicht gekommen“ nimmt denselben Wert als Vorgabe.",
    )  # fmt: skip
    herausnehmen_sperre_monate = models.PositiveSmallIntegerField(
        "Herausgenommene Kunden sperren für (Monate)", default=12,
        validators=[MinValueValidator(1), MaxValueValidator(120)],
        help_text="„Kunden herausnehmen“ setzt den Ausweis auf gestern und sperrt ab heute für "
        "so viele Monate. Erst danach kann sich der Kunde wieder anmelden.",
    )  # fmt: skip
    ausweis_notiz_tage = models.PositiveSmallIntegerField(
        "Notiz „Neuer Ausweis ist gedruckt“ löschen nach (Tagen)", default=14,
        validators=[MaxValueValidator(365)],
        help_text="Die Notiz, die der Ausweisdruck von selbst an die Ausgabestelle schreibt, geht "
        "nach so vielen Tagen in den Papierkorb. 0 = bleibt, bis sie jemand löscht.",
    )  # fmt: skip
    verlegung_vorlauf_wochen = models.PositiveSmallIntegerField(
        "Platz bei geplantem Umzug reservieren (Wochen vorher)", default=6,
        validators=[MaxValueValidator(52)],
        help_text="Ein geplanter Umzug in eine andere Kundengruppe (z. B. beim Schließen einer "
        "Ausgabestelle) belegt den Platz erst so viele Wochen vor dem Stichtag. Früher geplante "
        "Umzüge blockieren den Platz noch nicht. 0 = erst am Stichtag.",
    )  # fmt: skip
    nachfrist_sichtbar_tage = models.PositiveSmallIntegerField(
        "Ehemalige Kunden noch sichtbar (Tage)",
        default=60,
        validators=[MaxValueValidator(3650)],
        help_text="Wer aus der Kundengruppe gefallen ist (beendet, gesperrt, pausiert oder Ausweis "
        "abgelaufen), bleibt der früheren Ausgabestelle noch so viele Tage eingeschränkt sichtbar "
        "(nur ansehen, keine Abholung). 0 = sofort unsichtbar.",
    )
    zugriffe_aufbewahren_tage = models.PositiveSmallIntegerField(
        "Zugriffsprotokoll aufbewahren (Tage)",
        default=365,
        validators=[MinValueValidator(30), MaxValueValidator(3650)],
        help_text="Einträge, wer welchen Haushalt angesehen hat, werden danach gelöscht.",
    )
    ausweis_gueltig_monate = models.PositiveSmallIntegerField(
        "Ausweis gültig für … Monate (Vorschlag bei der Aufnahme)",
        default=12,
        validators=[MinValueValidator(1), MaxValueValidator(60)],
    )
    ausweis_bis_monatsende = models.BooleanField(
        "Gültigkeit bis zum Monatsende", default=True,
        help_text="z. B. Aufnahme am 24.10.2026, 12 Monate: gültig bis 31.10.2027.",
    )  # fmt: skip

    # Sammel-Verlängerung der Ausweise (ADR 0068)
    class Verlaengern(models.TextChoices):
        OHNE = "ohne", "ohne Bedingung (jeder Haushalt kann verlängern)"
        ALLE = "alle", "jede Person im Haushalt erfüllt mindestens eine Bedingung unten"
        EINE = "eine", "mindestens eine Person erfüllt mindestens eine Bedingung unten"

    verlaengern_regel = models.CharField(
        "Verlängern nur, wenn", max_length=5, choices=Verlaengern.choices, default=Verlaengern.OHNE,
        help_text="Die Bedingungen unten sind „oder“-verknüpft: Alter ODER eines der angehakten "
        "Merkmale genügt. Wer keine erfüllt, wird bei der Sammel-Verlängerung nicht verlängert.",
    )  # fmt: skip
    verlaengern_ab_alter = models.PositiveSmallIntegerField(
        "Bedingung: Alter ab", null=True, blank=True, default=60,
        validators=[MaxValueValidator(120)],
        help_text="Wer so alt ist, erfüllt die Bedingung. Leer = das Alter ist keine Bedingung.",
    )  # fmt: skip
    verlaengern_felder = models.ManyToManyField(
        "Zusatzfeld", blank=True, related_name="+",
        verbose_name="oder Bedingung: Ja/Nein-Merkmale", limit_choices_to={"typ": "ja_nein"},
        help_text="Wer eines der angehakten Merkmale hat (z. B. „Schwerbehindert“), erfüllt die "
        "Bedingung auch ohne das Alter. Keins angehakt = nur das Alter zählt. Gilt das Merkmal "
        "für den Haushalt, zählt es für alle Personen.",
    )  # fmt: skip
    verlaengern_einkommensarten = models.ManyToManyField(
        "Einkommensart", blank=True, related_name="+",
        verbose_name="Zusätzlich nötig: Einkommensarten",
        help_text="Sind welche gewählt, muss der Haushalt außerdem eine davon haben (z. B. "
        "Bürgergeld, Wohngeld) – zusätzlich zur Bedingung je Person, nicht stattdessen.",
    )  # fmt: skip

    class Ablehnung(models.TextChoices):
        NOTIZ = "notiz", "Notiz an die Ausgabestelle: Bedingung nicht erfüllt, Pause einlegen"
        PAUSIEREN = "pausieren", "Status „pausiert“ setzen und Notiz schreiben"
        ANZEIGEN = "anzeigen", "nur anzeigen, nichts ändern"

    verlaengern_ablehnung = models.CharField(
        "Wer die Bedingung nicht erfüllt", max_length=10, choices=Ablehnung.choices,
        default=Ablehnung.NOTIZ,
        help_text="Die gemeldete Notiz (z. B. „Bescheide geprüft …“) wird dabei gestrichen. Bei "
        "„Notiz“ bleibt der Status; der Ausweis läuft zu seinem Datum ab, und der Kunde fällt "
        "dann aus der Kundengruppe.",
    )  # fmt: skip
    verlaengern_sonst_pausieren_monate = models.PositiveSmallIntegerField(
        "Pause in Monaten", default=12, validators=[MinValueValidator(1), MaxValueValidator(60)],
        help_text="Steht in der Notiz an die Ausgabestelle (12 = „Pausenjahr“) bzw. bestimmt, bis "
        "wann pausiert wird.",
    )  # fmt: skip
    verlaengern_fruehestens_tage = models.PositiveSmallIntegerField(
        "Verlängern frühestens … Tage vor Ablauf", default=60, validators=[MaxValueValidator(365)],
        help_text="Wer früher gemeldet wird, wird nicht verlängert; die Ausgabestelle bekommt eine "
        "Notiz, ab wann es geht. 0 = jederzeit.",
    )  # fmt: skip
    krankmeldung = models.BooleanField(
        "Abwesenheit von Kunden (krank, Urlaub …)", default=False,
        help_text="Einlass und Verwaltung können eintragen, dass ein Kunde für eine Zeit abwesend "
        "ist – krank, in Reha, im Krankenhaus, im Urlaub, verhindert oder aus sonstigem Grund. Die "
        "Notiz verschwindet nach dem Ende von selbst und sobald der Kunde wieder abholt.",
    )  # fmt: skip
    # Wann eine Person als „schwerbehindert“ gilt (Merkmal, Ausweis, Vorrang; ADR 0092)
    sb_ab_gdb = models.PositiveSmallIntegerField(
        "Schwerbehindert ab Grad der Behinderung", default=50,
        choices=[(n, f"GdB {n}") for n in range(50, 101, 10)],
        help_text="Erst ab diesem GdB gilt eine Person als schwerbehindert (Merkmal am Einlass, "
        "Symbol auf dem Ausweis, Vorrang beim Aufruf).",
    )  # fmt: skip
    sb_merkzeichen = models.CharField(
        "und eines dieser Merkzeichen", max_length=100, blank=True,
        help_text="Keins angehakt = das Merkzeichen spielt keine Rolle. Sonst muss im "
        "Schwerbehindertenausweis mindestens eines der angehakten stehen.",
    )  # fmt: skip
    sb_immer_merkzeichen = models.CharField(
        "oder – bei jedem Grad – eines dieser Merkzeichen", max_length=100, blank=True,
        help_text="Wer eines der angehakten Merkzeichen hat, gilt als schwerbehindert, auch wenn "
        "sein Grad der Behinderung unter der Grenze oben liegt (z. B. GdB 80 mit „G“). Keins "
        "angehakt = es zählen nur Grad und Merkzeichen darüber.",
    )  # fmt: skip
    sb_ausweis_vorgelegt = models.BooleanField(
        "und Schwerbehindertenausweis vorgelegt", default=False,
        help_text="Nur wer den Ausweis gezeigt hat (Haken an der Person) gilt als schwerbehindert.",
    )  # fmt: skip

    class Meta:
        verbose_name = "Einstellungen Kundenstamm"
        verbose_name_plural = "Einstellungen Kundenstamm"

    def __str__(self):
        return "Einstellungen Kundenstamm"

    def save(self, *args, **kwargs):
        self.pk = self.EINZIGE_ID
        super().save(*args, **kwargs)

    @classmethod
    def laden(cls) -> "KundenEinstellungen":
        einstellungen, _ = cls.objects.get_or_create(pk=cls.EINZIGE_ID)
        return einstellungen


class Zusatzfeld(models.Model):
    """Von der Tafel selbst angelegtes Feld für Haushalte oder Personen."""

    class GiltFuer(models.TextChoices):
        HAUSHALT = "haushalt", "Haushalt"
        PERSON = "person", "jede Person"

    class Typ(models.TextChoices):
        JA_NEIN = "ja_nein", "Ja/Nein"
        AUSWAHL = "auswahl", "Auswahl"
        TEXT = "text", "Text"
        DATUM = "datum", "Datum"

    schluessel = models.CharField(
        "Schlüssel",
        max_length=40,
        unique=True,
        validators=[
            RegexValidator(
                r"^[a-z][a-z0-9_]*$",
                "Nur Kleinbuchstaben a–z, Ziffern und _, beginnend mit einem Buchstaben.",
            )
        ],
        help_text="Erscheint im Import als Spalte zusatz_<schlüssel>. Später nicht änderbar.",
    )
    bezeichnung = models.CharField("Bezeichnung", max_length=100)
    gilt_fuer = models.CharField(
        "Gilt für", max_length=10, choices=GiltFuer.choices, default=GiltFuer.PERSON
    )
    typ = models.CharField("Typ", max_length=10, choices=Typ.choices, default=Typ.JA_NEIN)
    optionen = models.TextField(
        "Auswahloptionen", blank=True, help_text="Nur für Typ Auswahl: eine Option je Zeile."
    )
    besondere_kategorie = models.BooleanField(
        "Besondere Kategorie (Art. 9 DSGVO)",
        default=False,
        help_text="Z. B. Gesundheitsdaten oder Angaben, die auf Religion schließen lassen. "
        "Nur berechtigte Rollen sehen das Feld, jeder Zugriff wird protokolliert. "
        "Dafür braucht die Tafel in der Regel eine ausdrückliche Einwilligung.",
    )
    reihenfolge = models.PositiveSmallIntegerField("Reihenfolge", default=0)
    aktiv = models.BooleanField("Aktiv", default=True)
    einlass = models.BooleanField(
        "Am Einlass anzeigen", default=False,
        help_text="Nur Ja/Nein: Steht es bei einer Person auf „ja“, sieht der Einlass es in den "
        "Kundendaten (Felder der besonderen Kategorie nur mit dem passenden Recht).",
    )  # fmt: skip
    ausweis = models.CharField(
        "Auf dem Ausweis", max_length=10, blank=True, choices=[
            ("", "nicht drucken"), ("rollstuhl", "Rollstuhl-Symbol"), ("kuerzel", "Kürzel")],
        help_text="Nur Ja/Nein: wird gedruckt, wenn eine Person „ja“ hat und die Ausweis-Vorlage "
        "das Element „Merkmale“ enthält. Achtung: Jeder, der den Ausweis sieht, sieht es dann.",
    )  # fmt: skip
    kuerzel = models.CharField(
        "Kürzel", max_length=4, blank=True, help_text="Für „Kürzel“ auf dem Ausweis, z. B. V."
    )

    class Meta:
        verbose_name = "Zusatzfeld"
        verbose_name_plural = "Zusatzfelder"
        ordering = ["reihenfolge", "bezeichnung"]

    def __str__(self):
        return self.bezeichnung

    def optionen_liste(self) -> list[str]:
        return [zeile.strip() for zeile in self.optionen.splitlines() if zeile.strip()]

    @property
    def fest(self) -> bool:
        """Mitgeliefertes Merkmal (ADR 0071): am festen Schlüssel erkannt, nicht löschbar."""
        from apps.core.auswahl import FESTE_MERKMALE

        return any(self.schluessel == s for s, *_ in FESTE_MERKMALE)

    def clean(self):
        if self.typ == self.Typ.AUSWAHL and not self.optionen_liste():
            raise ValidationError({"optionen": "Für eine Auswahl bitte mindestens eine Option."})

    def wert_lesen(self, text: str):
        """Wandelt einen Text aus dem Import in den gespeicherten Wert um.

        Leerer Text ergibt None. Unpassende Werte lösen UngueltigerWert aus.
        """
        text = (text or "").strip()
        if not text:
            return None
        if self.typ == self.Typ.JA_NEIN:
            return werte.ja_nein(text)
        if self.typ == self.Typ.DATUM:
            return werte.datum(text).isoformat()
        if self.typ == self.Typ.AUSWAHL:
            for option in self.optionen_liste():
                if option.lower() == text.lower():
                    return option
            raise werte.UngueltigerWert(f"keine gültige Option: {text!r}")
        return text

    def wert_anzeigen(self, wert) -> str:
        """Gespeicherten Wert für die Anzeige aufbereiten; None ergibt einen leeren Text."""
        if wert is None or wert == "":
            return ""
        if self.typ == self.Typ.JA_NEIN:
            return "ja" if wert else "nein"
        if self.typ == self.Typ.DATUM:
            try:
                return dt.date.fromisoformat(wert).strftime("%d.%m.%Y")
            except (TypeError, ValueError):
                return str(wert)
        return str(wert)

    @property
    def import_spalte(self) -> str:
        return f"zusatz_{self.schluessel}"


class Ausgabestelle(models.Model):
    name = models.CharField("Name", max_length=100, unique=True)
    aktiv = models.BooleanField("Aktiv", default=True)
    schliesst_am = models.DateField(
        "Schließt am (letzter Tag)", null=True, blank=True,
        help_text="Letzter Ausgabetag. Ab dem Tag danach wird die Ausgabestelle automatisch ins "
        "Archiv geschoben; ihre Kundengruppen laufen dann nicht mehr. Leeren hebt das wieder auf.",
    )  # fmt: skip
    strasse = models.CharField("Straße und Hausnummer", max_length=200, blank=True)
    plz = models.CharField("PLZ", max_length=10, blank=True)
    ort = models.CharField("Ort", max_length=100, blank=True)
    telefon = models.CharField("Telefon", max_length=50, blank=True)
    telefon_kunden = models.CharField("Telefon für Kunden", max_length=50, blank=True,
                                      help_text="Nummer, die Kunden bekommen.")  # fmt: skip
    fax = models.CharField("Fax", max_length=50, blank=True)
    email = models.EmailField("E-Mail", blank=True)
    plaetze = models.PositiveIntegerField("Plätze", null=True, blank=True,
                                          help_text="Haushalte je Ausgabe.")  # fmt: skip
    helfer = models.PositiveIntegerField("Helfer", null=True, blank=True,
                                         help_text="Helfer je Ausgabe.")  # fmt: skip
    barrierefrei = models.BooleanField("Barrierefrei", null=True, blank=True)
    wlan = models.CharField("WLAN", max_length=10, blank=True, choices=WLAN)
    anmerkung = models.TextField(
        "Allgemeine Anmerkungen", blank=True,
        help_text="Z. B. Zugang, Parken, Barrierefreiheit, Schlüssel, Besonderheiten.",
    )  # fmt: skip
    ausweise_hier = models.BooleanField(
        "Gedruckte Ausweise liegen hier", default=False,
        help_text="Z. B. die Zentrale: Nach dem Druck heißt die Nachricht „Neuer Ausweis ist "
        "gedruckt und liegt im Schrank“ statt „… wird zur Ausgabestelle geschickt“.",
    )  # fmt: skip
    dienstplan_sichtbar = models.BooleanField(
        "Dienstplan auf dem Tablet zeigen", default=False,
        help_text="Nur wenn eingeschaltet, sieht das Konto dieser Ausgabestelle (Einlass-Tablet) "
        "den Dienstplan und die eigenen Dienste im Menü (ADR 0059).",
    )  # fmt: skip

    class Meta:
        verbose_name = "Ausgabestelle"
        verbose_name_plural = "Ausgabestellen"
        ordering = ["name"]

    def __str__(self):
        return self.name

    @property
    def anschrift(self) -> str:
        return ", ".join(t for t in (self.strasse, f"{self.plz} {self.ort}".strip()) if t)


class AusgabestelleZeit(models.Model):
    """Regelmäßige Zeit an einer Ausgabestelle (Ausgabe, Anlieferung …)."""

    class Wochentag(models.IntegerChoices):
        MO, DI, MI, DO, FR, SA, SO = (
            (0, "Montag"),
            (1, "Dienstag"),
            (2, "Mittwoch"),
            (3, "Donnerstag"),
            (4, "Freitag"),
            (5, "Samstag"),
            (6, "Sonntag"),
        )

    ausgabestelle = models.ForeignKey(Ausgabestelle, on_delete=models.CASCADE,
                                      related_name="zeiten")  # fmt: skip
    wochentag = models.PositiveSmallIntegerField("Wochentag", choices=Wochentag.choices)
    von = models.TimeField("von")
    bis = models.TimeField("bis", null=True, blank=True)
    art = models.CharField("Art", max_length=50, default="Ausgabe")
    hinweis = models.CharField("Hinweis", max_length=100, blank=True,
                               help_text="Z. B. „nur in geraden Kalenderwochen“.")  # fmt: skip

    class Meta:
        verbose_name = "Zeit der Ausgabestelle"
        verbose_name_plural = "Zeiten der Ausgabestellen"
        ordering = ["wochentag", "von"]

    def __str__(self):
        bis = f"–{self.bis:%H:%M}" if self.bis else ""
        return f"{self.get_wochentag_display()} {self.von:%H:%M}{bis} {self.art}"


class AusgabestelleKontakt(models.Model):
    """Ansprechpartner einer Ausgabestelle: registrierte Mitarbeitende oder extern (Name)."""

    ausgabestelle = models.ForeignKey(Ausgabestelle, on_delete=models.CASCADE,
                                      related_name="kontakte")  # fmt: skip
    zustaendigkeit = models.CharField("Zuständigkeit", max_length=50)
    benutzer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="ausgabestellen_kontakte", verbose_name="Mitarbeiter/in",
    )  # fmt: skip
    name = models.CharField(
        "Name (extern)", max_length=150, blank=True,
        help_text="Nur, wenn die Person kein Konto in bintafeln hat.",
    )  # fmt: skip
    telefon = models.CharField("Telefon", max_length=50, blank=True)
    email = models.EmailField("E-Mail", blank=True)

    class Meta:
        verbose_name = "Ansprechpartner der Ausgabestelle"
        verbose_name_plural = "Ansprechpartner der Ausgabestellen"
        ordering = ["pk"]

    def __str__(self):
        return f"{self.anzeige_name} ({self.zustaendigkeit})"

    @property
    def anzeige_name(self) -> str:
        if self.benutzer_id:
            return self.benutzer.get_full_name() or self.benutzer.get_username()
        return self.name

    @property
    def anzeige_email(self) -> str:
        return self.email or (self.benutzer.email if self.benutzer_id else "")

    def clean(self):
        if not self.benutzer_id and not self.name.strip():
            raise ValidationError("Bitte Mitarbeiter/in wählen oder einen Namen eintragen.")


class Kundengruppe(models.Model):
    """Fester Abholtermin an einer Ausgabestelle."""

    kuerzel = models.CharField("Kürzel", max_length=20, blank=True)
    name = models.CharField("Name", max_length=100, unique=True)
    ausgabestelle = models.ForeignKey(
        Ausgabestelle,
        verbose_name="Ausgabestelle",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
    )
    wochentage = models.CharField("Wochentage", max_length=30, blank=True)
    uhrzeit = models.TimeField("Uhrzeit", null=True, blank=True)
    maximum = models.PositiveIntegerField("Maximum Haushalte", null=True, blank=True)
    maximum_neu = models.PositiveIntegerField(
        "Neues Maximum", null=True, blank=True,
        help_text="Geplante Änderung: gilt ab dem Datum daneben von selbst und zählt schon in "
        "der Vorschau der Wochenübersicht.",
    )  # fmt: skip
    maximum_ab = models.DateField("Neues Maximum gilt ab", null=True, blank=True)
    farbe = models.CharField(
        "Farbe", max_length=10, blank=True, choices=GRUPPENFARBEN,
        help_text="Zur schnellen Erkennung am Einlass.",
    )  # fmt: skip
    aktiv = models.BooleanField("Aktiv", default=True)
    intern = models.BooleanField(
        "Interne Gruppe (zum Parken)",
        default=False,
        help_text="Zum vorübergehenden Parken von Haushalten. Erscheint nicht in der "
        "Kapazitätsübersicht und in keiner Statistik oder Auswertung; bleibt aber zum Zuordnen "
        "wählbar.",
    )

    class Meta:
        verbose_name = "Kundengruppe"
        verbose_name_plural = "Kundengruppen"
        ordering = ["kuerzel", "name"]
        constraints = [
            models.UniqueConstraint(
                fields=["kuerzel"],
                condition=~models.Q(kuerzel=""),
                name="kundengruppe_kuerzel_eindeutig",
            )
        ]

    def __str__(self):
        return f"{self.kuerzel} – {self.name}" if self.kuerzel else self.name

    @property
    def maximum_anzeige(self) -> str:
        """Maximum für Listen, mit der geplanten Änderung: „40 → 50 ab 01.12.2026“."""
        jetzt = "" if self.maximum is None else str(self.maximum)
        if self.maximum_ab and self.maximum_neu is not None:
            return f"{jetzt or '–'} → {self.maximum_neu} ab {self.maximum_ab:%d.%m.%Y}"
        return jetzt

    def maximum_am(self, datum):
        """Maximum an einem Tag: ab ``maximum_ab`` das geplante neue (ADR 0174)."""
        if self.maximum_ab and self.maximum_neu is not None and datum >= self.maximum_ab:
            return self.maximum_neu
        return self.maximum

    @property
    def mit_stelle(self) -> str:
        """Anzeige „Ausgabestelle · Gruppe“ – aber ohne den Ausgabestellen-Namen doppelt, wenn
        der Gruppenname schon damit beginnt („Zentrale · Zentrale Mo“ → „Zentrale Mo“)."""
        stelle = self.ausgabestelle.name if self.ausgabestelle_id else ""
        if not stelle:
            return self.name
        if self.name.casefold() == stelle.casefold() or self.name.casefold().startswith(
            stelle.casefold() + " "
        ):
            return self.name
        return f"{stelle} · {self.name}"


class Einkommensart(models.Model):
    bezeichnung = models.CharField("Bezeichnung", max_length=100, unique=True)
    aktiv = models.BooleanField("Aktiv", default=True)

    class Meta:
        verbose_name = "Einkommensart"
        verbose_name_plural = "Einkommensarten"
        ordering = ["bezeichnung"]

    def __str__(self):
        return self.bezeichnung


class Haushalt(models.Model):
    class Status(models.TextChoices):
        AKTIV = "aktiv", "aktiv"
        PAUSIERT = "pausiert", "pausiert"
        GESPERRT = "gesperrt", "gesperrt"
        BEENDET = "beendet", "beendet"
        VERSTORBEN = "verstorben", "verstorben"

    # zählen nirgends mehr mit (Belegung der Kundengruppen, Statistik)
    NICHT_MEHR = (Status.BEENDET, Status.VERSTORBEN)

    kundennummer = models.CharField("Kundennummer", max_length=20, unique=True)
    status = models.CharField("Status", max_length=10, choices=Status.choices, default=Status.AKTIV)
    # „pausiert“ (Ausweis abgelaufen) oder „gesperrt“ (Sperre eingetragen) vom Programm gesetzt
    # (ADR 0176): Nur dann stellt es den Status auch wieder zurück. Von Hand gesetzte Status
    # fasst die Automatik nie an.
    status_automatisch = models.BooleanField(default=False, editable=False)
    status_seit = models.DateField("Status seit", null=True, blank=True, editable=False)
    kundengruppe = models.ForeignKey(
        Kundengruppe,
        verbose_name="Kundengruppe",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="haushalte",
    )
    kunde_seit = models.DateField("Kunde seit", null=True, blank=True)
    ausweis_gueltig_bis = models.DateField("Ausweis gültig bis", null=True, blank=True)
    letzter_besuch = models.DateField("Letzter Besuch", null=True, blank=True)
    einkommensart = models.ForeignKey(
        Einkommensart,
        verbose_name="Einkommensart",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )
    strasse = models.CharField("Straße und Hausnummer", max_length=200, blank=True)
    plz = models.CharField("PLZ", max_length=10, blank=True)
    ort = models.CharField("Ort", max_length=100, blank=True)
    telefon = models.CharField("Telefon", max_length=50, blank=True)
    email = models.EmailField("E-Mail", blank=True)
    kontostand = models.DecimalField(
        "Kontostand (Euro)",
        max_digits=8,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Stand des Kundenkontos laut Import. Buchungen folgen mit der Ausgabe.",
    )
    # Nur gesetzt, wenn der Import keine einzelnen Angehörigen enthält.
    anzahl_erwachsene = models.PositiveSmallIntegerField("Erwachsene", null=True, blank=True)
    anzahl_kinder = models.PositiveSmallIntegerField("Kinder", null=True, blank=True)
    zusatz = models.JSONField("Zusatzfelder", default=dict, blank=True)
    importiert_am = models.DateTimeField("Importiert am", default=timezone.now)
    # In bintafeln von Hand geändert (ADR 0025); der nächste Import ersetzt die Änderungen.
    aufgenommen_am = models.DateTimeField(
        "In bintafeln aufgenommen am", null=True, blank=True,
        help_text="Gesetzt vom Aufnahme-Assistenten; der Import-Abgleich fragt dann nach.",
    )  # fmt: skip
    geaendert_am = models.DateTimeField("In bintafeln geändert am", null=True, blank=True)
    geaendert_von = models.CharField("In bintafeln geändert von", max_length=150, blank=True)

    class Meta:
        verbose_name = "Haushalt"
        verbose_name_plural = "Haushalte"
        ordering = ["kundennummer"]

    def __str__(self):
        return f"Haushalt {self.kundennummer}"

    def save(self, *args, **kwargs):
        """Hält fest, seit wann der Status gilt (für die Frist bei „verstorben“)."""
        if self.status != getattr(self, "_status_geladen", None):
            self.status_seit = timezone.localdate()
            # Wer den Status von Hand setzt, nimmt den Kunden aus der Automatik (die Regel in
            # status.py schreibt per update() und kommt hier nicht vorbei)
            self.status_automatisch = False
            felder = kwargs.get("update_fields")
            if felder is not None and "status" in felder:
                kwargs["update_fields"] = [*felder, "status_seit", "status_automatisch"]
        super().save(*args, **kwargs)
        self._status_geladen = self.status

    def besuch_uhrzeit(self):
        """Uhrzeit der letzten Abholung am Tag des letzten Besuchs, falls bekannt."""
        if not self.letzter_besuch:
            return None
        if hasattr(self, "besuch_zeit"):  # aus der Liste (Subquery), spart Abfragen
            return self.besuch_zeit
        a = (self.abholungen.filter(datum=self.letzter_besuch, uhrzeit__isnull=False)
             .order_by("-uhrzeit").first())  # fmt: skip
        return a.uhrzeit if a else None

    def letzter_besuch_zeitpunkt(self) -> dt.date | dt.datetime | None:
        """Datum mit Uhrzeit, falls bekannt (z. B. 24.10.2026 15:52), sonst nur das Datum."""
        if not self.letzter_besuch:
            return None
        zeit = self.besuch_uhrzeit()
        return dt.datetime.combine(self.letzter_besuch, zeit) if zeit else self.letzter_besuch

    @staticmethod
    def mit_besuch_zeit(qs):
        """Uhrzeit der letzten Abholung am letzten Besuchstag gleich mitladen (eine Abfrage für
        die ganze Liste statt einer je Haushalt)."""
        letzte = (Abholung.objects.filter(haushalt=models.OuterRef("pk"),
                                          datum=models.OuterRef("letzter_besuch"),
                                          uhrzeit__isnull=False)
                  .order_by("-uhrzeit").values("uhrzeit")[:1])  # fmt: skip
        return qs.annotate(besuch_zeit=models.Subquery(letzte))

    def stand(self, stichtag: dt.date | None = None) -> str:
        """Status, wie er am Einlass gilt: Eine laufende Sperre zählt als „gesperrt“, auch wenn
        das Feld „Status“ noch „aktiv“ sagt; aktive Haushalte ohne Kundengruppe sind als solche
        gekennzeichnet (ADR 0061)."""
        if self.status == self.Status.AKTIV:
            if any(s.ist_aktiv(stichtag) for s in self.sperren.all()):
                return "gesperrt"
            if self.kundengruppe_id is None:
                return "ohne Kundengruppe"
        return self.get_status_display()

    @property
    def letzter_besuch_text(self) -> str:
        """„24.10.2026 13:40“, ohne bekannte Uhrzeit nur das Datum, sonst leer."""
        if not self.letzter_besuch:
            return ""
        zeit = self.besuch_uhrzeit()
        return f"{self.letzter_besuch:%d.%m.%Y}" + (f" {zeit:%H:%M}" if zeit else "")

    @classmethod
    def from_db(cls, db, field_names, values):
        h = super().from_db(db, field_names, values)
        if "status" in field_names:
            h._status_geladen = h.status
        return h

    @property
    def hauptperson(self):
        return self.personen.filter(ist_hauptperson=True).first()

    def groesse(self, kind_bis_alter: int, stichtag: dt.date | None = None) -> tuple[int, int]:
        """(Erwachsene, Kinder). Ohne Altersangabe zählt eine Person als erwachsen."""
        personen = list(self.personen.all())
        if len(personen) <= 1 and (self.anzahl_erwachsene or self.anzahl_kinder):
            return self.anzahl_erwachsene or 0, self.anzahl_kinder or 0
        kinder = sum(1 for p in personen if p.ist_kind(kind_bis_alter, stichtag))
        return len(personen) - kinder, kinder


class Person(models.Model):
    haushalt = models.ForeignKey(Haushalt, on_delete=models.CASCADE, related_name="personen")
    ist_hauptperson = models.BooleanField("Hauptperson", default=False)
    anrede = models.CharField("Anrede", max_length=30, blank=True)
    vorname = models.CharField("Vorname", max_length=100)
    nachname = models.CharField("Nachname", max_length=100)
    geburtsdatum = models.DateField("Geburtsdatum", null=True, blank=True)
    staatsangehoerigkeit = models.CharField("Staatsangehörigkeit", max_length=100, blank=True)
    familienstand = models.CharField("Familienstand", max_length=50, blank=True)
    zusatz = models.JSONField("Zusatzfelder", default=dict, blank=True)
    # Normalisierter Name für die Trigramm-Vorauswahl beim Abgleich (wird aus Vor-/Nachname
    # berechnet, siehe apps.kunden.namen; nicht von Hand pflegen).
    such_name = models.CharField(max_length=201, blank=True, default="", editable=False)

    class Meta:
        verbose_name = "Person"
        verbose_name_plural = "Personen"
        ordering = ["-ist_hauptperson", "geburtsdatum", "nachname", "vorname"]
        constraints = [
            models.UniqueConstraint(
                fields=["haushalt"],
                condition=models.Q(ist_hauptperson=True),
                name="eine_hauptperson_je_haushalt",
            )
        ]
        indexes = [
            GinIndex(
                name="kunden_person_such_trgm",
                fields=["such_name"],
                opclasses=["gin_trgm_ops"],
            )
        ]

    def __str__(self):
        return f"{self.vorname} {self.nachname}"

    def save(self, *args, **kwargs):
        self.such_name = namen.such_name(self.vorname, self.nachname)
        super().save(*args, **kwargs)

    def alter(self, stichtag: dt.date | None = None) -> int | None:
        if self.geburtsdatum is None:
            return None
        stichtag = stichtag or timezone.localdate()
        g = self.geburtsdatum
        return stichtag.year - g.year - ((stichtag.month, stichtag.day) < (g.month, g.day))

    def ist_kind(self, kind_bis_alter: int, stichtag: dt.date | None = None) -> bool:
        alter = self.alter(stichtag)
        return alter is not None and alter < kind_bis_alter

    def alter_farbklasse(self, stichtag: dt.date | None = None) -> str:
        """CSS-Klasse zum Einfärben der Altersangabe am Einlass: Geschlecht aus der Anrede
        (Frau → rosa „w“, Herr → blau „m“, sonst neutral „n“) und Altersband (unter 18 hell,
        18–65 kräftig, über 65 sehr dunkel). Leer, wenn kein Geburtsdatum vorliegt (dann wird
        auch kein Alter angezeigt)."""
        alter = self.alter(stichtag)
        if alter is None:
            return ""
        geschlecht = {"Frau": "w", "Herr": "m"}.get(self.anrede, "n")
        band = "jung" if alter < 18 else "alt" if alter > 65 else "mittel"
        return f"alter-{geschlecht}-{band}"


class Abholer(models.Model):
    haushalt = models.ForeignKey(Haushalt, on_delete=models.CASCADE, related_name="abholer")
    vorname = models.CharField("Vorname", max_length=100)
    nachname = models.CharField("Nachname", max_length=100)
    geburtsdatum = models.DateField("Geburtsdatum", null=True, blank=True)
    eigene_kundennummer = models.CharField("Eigene Kundennummer", max_length=20, blank=True)

    class Meta:
        verbose_name = "Abholberechtigte Person"
        verbose_name_plural = "Abholberechtigte"

    def __str__(self):
        return f"{self.vorname} {self.nachname}"


class Sperre(models.Model):
    haushalt = models.ForeignKey(Haushalt, on_delete=models.CASCADE, related_name="sperren")
    von = models.DateField("Von")
    bis = models.DateField("Bis", null=True, blank=True)
    begruendung = models.TextField("Begründung", blank=True)
    eingetragen_von = models.CharField("Eingetragen von", max_length=100, blank=True)
    # „Kunden herausnehmen“ (ADR 0177): Diese Sperre gehört zu einer Herausnahme; das Ausweisdatum
    # von vorher steht hier, damit sich die Herausnahme zurücknehmen lässt.
    herausnahme = models.BooleanField(default=False, editable=False)
    ausweis_vorher = models.DateField(null=True, blank=True, editable=False)

    class Meta:
        verbose_name = "Sperre"
        verbose_name_plural = "Sperren"
        ordering = ["-von"]

    def __str__(self):
        return f"Sperre ab {self.von:%d.%m.%Y}"

    def ist_aktiv(self, stichtag: dt.date | None = None) -> bool:
        stichtag = stichtag or timezone.localdate()
        return self.von <= stichtag and (self.bis is None or stichtag <= self.bis)


class Bemerkung(models.Model):
    haushalt = models.ForeignKey(Haushalt, on_delete=models.CASCADE, related_name="bemerkungen")
    datum = models.DateField("Datum")
    text = models.TextField("Text")
    verfasst_von = models.CharField("Verfasst von", max_length=100, blank=True)

    class Meta:
        verbose_name = "Interne Anmerkung"
        verbose_name_plural = "Interne Anmerkungen"
        ordering = ["-datum"]

    def __str__(self):
        return f"Anmerkung vom {self.datum:%d.%m.%Y}"


class Notiz(models.Model):
    """Notiz zu einem Haushalt, in bintafeln geschrieben (Einlass, Büro, Admin).

    Hängt an der Kundennummer, nicht am Datensatz: Der Import ersetzt die Haushalte, die
    Notizen bleiben. Gibt es die Kundennummer nicht mehr, werden sie gelöscht.
    """

    kundennummer = models.CharField("Kundennummer", max_length=20, db_index=True)
    text = models.TextField("Notiz", max_length=1000)
    erstellt_am = models.DateTimeField("Geschrieben am", default=timezone.now)
    verfasst_von = models.CharField("Verfasst von", max_length=100, blank=True)
    benutzer = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="+", verbose_name="Geschrieben von (Konto)",
    )  # fmt: skip
    # Von der Verwaltung ausdrücklich an die Ausgabestelle gerichtet: steht auf deren Startseite,
    # bis jemand dort „gelesen“ klickt
    an_stelle = models.BooleanField("An die Ausgabestelle", default=False)
    # Antwort auf eine Nachricht: an die Ausgabestelle, die geschrieben hat (auch bei fremden
    # Kunden); leer = die Ausgabestelle der Kundengruppe
    fuer_stelle = models.ForeignKey(
        "Ausgabestelle", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
        verbose_name="Für Ausgabestelle",
    )  # fmt: skip
    gelesen_am = models.DateTimeField("Gelesen am", null=True, blank=True)
    gelesen_von = models.CharField("Gelesen von", max_length=150, blank=True)
    # Abwesenheit/Krankmeldung (ADR 0075): gilt von … bis; wird nach dem Ende gelöscht. Die
    # Feldnamen bleiben krank_* (Stabilität von DB, Import, Datensicherung), auch für Urlaub u. Ä.
    krank_von = models.DateField("Abwesend von", null=True, blank=True)
    krank_bis = models.DateField("Abwesend bis", null=True, blank=True)
    krank_grund = models.CharField("Grund", max_length=20, blank=True, choices=ABWESENHEIT_GRUENDE)
    # Vom Programm geschriebene Notiz mit Verfallstag (z. B. „Neuer Ausweis ist gedruckt“): geht an
    # diesem Tag von selbst in den Papierkorb
    loeschen_am = models.DateField("Löschen am", null=True, blank=True)

    class Zweck(models.TextChoices):
        """Vom Programm geschriebene Notizen, die von selbst verschwinden (ADR 0173 Nachtrag):
        zum Wechselwunsch/Platzangebot beim ersten Besuch danach (``wechsel.erledigte_notizen()``),
        „Ausweis drucken“ nach einem Wechsel, sobald der Ausweis gedruckt ist."""

        WECHSEL = "wechsel", "Wechselwunsch oder Platzangebot"
        AUSWEIS = "ausweis", "Ausweis drucken nach einem Wechsel"

    zweck = models.CharField("Zweck", max_length=10, blank=True, choices=Zweck.choices)

    class Meta:
        verbose_name = "Notiz"
        verbose_name_plural = "Notizen"
        ordering = ["-erstellt_am"]

    def __str__(self):
        return f"Notiz vom {timezone.localtime(self.erstellt_am):%d.%m.%Y}"

    @property
    def abwesenheit_titel(self) -> str:
        """„Krank gemeldet“ bei Gesundheitsgründen (Gesundheitsdaten), sonst „Abwesend“."""
        gesundheit = {wert for wert, _ in KRANK_GRUENDE}
        return "Krank gemeldet" if self.krank_grund in gesundheit else "Abwesend"

    def darf_loeschen(self, benutzer) -> bool:
        """Mit Recht „Alle Notizen löschen“ jede; sonst nur die eigenen – an jedem Tag."""
        from apps.konten import rollen

        if rollen.hat_recht(benutzer, "kunden.notizen_loeschen"):
            return True
        return self.benutzer_id is not None and self.benutzer_id == benutzer.pk


class NotizVorlage(models.Model):
    """Vorgefertigter Notiztext: am Einlass mit einem Knopf als Notiz gespeichert."""

    text = models.CharField("Text", max_length=200)
    reihenfolge = models.PositiveSmallIntegerField("Reihenfolge", default=0)
    aktiv = models.BooleanField("Aktiv", default=True)
    melden = models.CharField(
        "Meldet der Verwaltung", max_length=20, choices=NACHRICHT_ANLIEGEN, blank=True,
        help_text="Leer: nur Notiz. Sonst schickt der Knopf zusätzlich eine Nachricht mit diesem "
        "Anliegen, z. B. „Bescheid geprüft – Ausweis verlängern“ für die Sammel-Verlängerung.",
    )  # fmt: skip

    class Meta:
        verbose_name = "Notiz-Vorlage"
        verbose_name_plural = "Notiz-Vorlagen"
        ordering = ["reihenfolge", "text"]

    def __str__(self):
        return self.text

    @property
    def fest(self) -> bool:
        """Vorlage zu einem Anliegen, auf das das Programm reagiert: nicht löschbar."""
        return self.melden in FESTE_ANLIEGEN


class Nachricht(models.Model):
    """Nachricht einer Ausgabestelle an die Verwaltung zu einem Kunden, den sie nicht aufrufen darf
    (ADR 0062). Hängt an der Kundennummer; erledigte werden nach ``AUFBEWAHREN_TAGE`` gelöscht."""

    AUFBEWAHREN_TAGE = 90

    kundennummer = models.CharField("Kundennummer", max_length=20, db_index=True)
    anliegen = models.CharField("Anliegen", max_length=20, choices=NACHRICHT_ANLIEGEN,
                                default="sonstiges")  # fmt: skip
    text = models.TextField("Nachricht", max_length=1000, blank=True)
    stelle = models.ForeignKey("Ausgabestelle", null=True, blank=True, on_delete=models.SET_NULL,
                               related_name="+", verbose_name="Ausgabestelle")  # fmt: skip
    erstellt_am = models.DateTimeField("Geschrieben am", default=timezone.now)
    von = models.CharField("Von", max_length=150, blank=True)
    erledigt_am = models.DateTimeField("Erledigt am", null=True, blank=True)
    erledigt_von = models.CharField("Erledigt von", max_length=150, blank=True)
    # Was die Verwaltung getan hat, z. B. „Ausweis verlängert bis 30.11.2027“ (ADR 0068)
    ergebnis = models.CharField("Ergebnis", max_length=300, blank=True)

    class Meta:
        verbose_name = "Nachricht zu einem Kunden"
        verbose_name_plural = "Nachrichten zu Kunden"
        ordering = ["-erstellt_am"]

    def __str__(self):
        return f"Nachricht zu {self.kundennummer}"


class Wechselwunsch(models.Model):
    """Ein Kunde möchte die Uhrzeit, den Tag oder die Ausgabestelle wechseln (ADR 0173).
    Eingetragen am Einlass oder im Büro, entschieden von jemandem mit dem Recht
    ``kunden.wechsel_entscheiden``. Hängt an der Kundennummer; erledigte werden nach
    ``AUFBEWAHREN_TAGE`` gelöscht. Regeln nur in ``apps/kunden/wechsel.py``."""

    AUFBEWAHREN_TAGE = 90

    class Art(models.TextChoices):
        UHRZEIT = "uhrzeit", "andere Uhrzeit am selben Tag"
        TAG = "tag", "anderer Tag"
        STELLE = "stelle", "andere Ausgabestelle"
        TAFEL = "tafel", "von der Tafel aus"

    class Status(models.TextChoices):
        OFFEN = "offen", "offen"
        GENEHMIGT = "genehmigt", "genehmigt"
        ABGELEHNT = "abgelehnt", "abgelehnt"

    kundennummer = models.CharField("Kundennummer", max_length=20, db_index=True)
    art = models.CharField("Was soll sich ändern", max_length=10, choices=Art.choices)
    # als Text festgehalten, wie es beim Eintragen hieß – Gruppen können sich später ändern
    bisher = models.CharField("Bisherige Kundengruppe", max_length=150, blank=True)
    wunsch = models.CharField("Wunsch", max_length=300)
    wunsch_gruppe = models.ForeignKey(
        "Kundengruppe", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
        verbose_name="Gewünschte Kundengruppe",
    )  # fmt: skip
    anmerkung = models.CharField("Anmerkung", max_length=300, blank=True)
    ohne_email = models.BooleanField("Kunde hat keine E-Mail-Adresse", default=False)
    stelle = models.ForeignKey("Ausgabestelle", null=True, blank=True, on_delete=models.SET_NULL,
                               related_name="+", verbose_name="Eingetragen an")  # fmt: skip
    erstellt_am = models.DateTimeField("Eingetragen am", default=timezone.now)
    von = models.CharField("Eingetragen von", max_length=150, blank=True)
    status = models.CharField("Stand", max_length=10, choices=Status.choices,
                              default=Status.OFFEN)  # fmt: skip
    entschieden_am = models.DateTimeField("Entschieden am", null=True, blank=True)
    entschieden_von = models.CharField("Entschieden von", max_length=150, blank=True)
    neue_gruppe = models.CharField("Neue Kundengruppe", max_length=150, blank=True)
    ab = models.DateField("Wechsel ab", null=True, blank=True)
    antwort = models.CharField("Antwort an den Kunden", max_length=500, blank=True)
    mail_stand = models.CharField("E-Mail an den Kunden", max_length=200, blank=True)
    # Angebot eines Platzes per E-Mail, das der Kunde über einen Link bestätigt (ADR 0175).
    # Gespeichert wird nur die Prüfsumme des Schlüssels aus dem Link.
    angebot_gruppe = models.ForeignKey(
        "Kundengruppe", null=True, blank=True, on_delete=models.SET_NULL, related_name="+",
        verbose_name="Angebotene Kundengruppe",
    )  # fmt: skip
    angebot_text = models.CharField("Angebot", max_length=150, blank=True)
    angebot_ab = models.DateField("Angebot: Wechsel ab", null=True, blank=True)
    angebot_am = models.DateTimeField("Angeboten am", null=True, blank=True)
    angebot_bis = models.DateField("Angebot gilt bis", null=True, blank=True)
    angebot_von = models.CharField("Angeboten von", max_length=150, blank=True)
    angebot_zusatz = models.CharField("Zusatz zum Angebot", max_length=500, blank=True)
    angebot_schluessel = models.CharField(max_length=64, blank=True, db_index=True,
                                          editable=False)  # fmt: skip
    angebot_antwort = models.CharField(
        "Antwort des Kunden", max_length=5, blank=True,
        choices=[("ja", "vom Kunden bestätigt"), ("nein", "vom Kunden abgelehnt")],
    )  # fmt: skip
    angebot_antwort_am = models.DateTimeField("Antwort am", null=True, blank=True)
    # Der Wunsch ist genehmigt, der Kunde muss nur noch bestätigen (ADR 0182) – sonst ein Angebot
    angebot_genehmigt = models.BooleanField("Genehmigt, wartet auf Bestätigung", default=False)

    class Meta:
        verbose_name = "Wechselwunsch"
        verbose_name_plural = "Wechselwünsche"
        ordering = ["-erstellt_am"]

    def __str__(self):
        return f"Wechselwunsch zu {self.kundennummer}"

    @property
    def angebot_laeuft(self) -> bool:
        """Angeboten, noch nicht beantwortet und die Frist läuft noch: Der Platz ist reserviert."""
        return bool(
            self.status == self.Status.OFFEN and self.angebot_am and not self.angebot_antwort
            and self.angebot_bis and self.angebot_bis >= timezone.localdate()
        )  # fmt: skip

    @property
    def angebot_stand(self) -> str:
        """Für die Liste: „angeboten am …, Antwort bis …“ / „vom Kunden abgelehnt“ / „keine
        Antwort“."""
        if not self.angebot_am:
            return ""
        was = f"{self.angebot_text}, ab {self.angebot_ab:%d.%m.%Y}" if self.angebot_ab else ""
        wort = "genehmigt" if self.angebot_genehmigt else "angeboten"
        am = f"{wort} am {timezone.localtime(self.angebot_am):%d.%m.%Y}"
        if self.angebot_antwort:
            return f"{was} – {am}, {self.get_angebot_antwort_display()}"
        if self.angebot_laeuft:
            return f"{was} – {am}, Antwort bis {self.angebot_bis:%d.%m.%Y}"
        return f"{was} – {am}, keine Antwort (Frist abgelaufen)"


class Ausweisdruck(models.Model):
    """Ein Sammeldruck „Alle gemeldeten Ausweise drucken“ (ADR 0167). Hält fest, welche Meldungen
    er erledigt und welche Notizen er geschrieben oder gestrichen hat – damit sich der ganze
    Druck zurücknehmen lässt, wenn der Drucker nichts ausgegeben hat. Logik in
    ``apps/kunden/an_stelle.py``; nach ``AUFBEWAHREN_TAGE`` gelöscht."""

    AUFBEWAHREN_TAGE = 90

    gedruckt_am = models.DateTimeField("Gedruckt am", default=timezone.now)
    von = models.CharField("Gedruckt von", max_length=150, blank=True)
    benutzer = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                 on_delete=models.SET_NULL, related_name="+")  # fmt: skip
    kundennummern = models.JSONField("Kundennummern", default=list)
    nachrichten = models.JSONField("Erledigte Meldungen", default=list)
    antworten = models.JSONField("Notizen an die Ausgabestellen", default=list)
    # Die beim Druck gestrichenen Notizen „Neuen Ausweis drucken“, zum Wiederherstellen
    gestrichen = models.JSONField("Gestrichene Notizen", default=list)
    bestaetigt_am = models.DateTimeField("Als gedruckt bestätigt am", null=True, blank=True)
    zurueckgenommen_am = models.DateTimeField("Zurückgenommen am", null=True, blank=True)
    entschieden_von = models.CharField("Entschieden von", max_length=150, blank=True)

    class Meta:
        verbose_name = "Ausweisdruck"
        verbose_name_plural = "Ausweisdrucke"
        ordering = ["-gedruckt_am"]

    def __str__(self):
        return f"Ausweisdruck {self.gedruckt_am:%d.%m.%Y %H:%M}"

    @property
    def offen(self) -> bool:
        return self.bestaetigt_am is None and self.zurueckgenommen_am is None


class StellenNachricht(models.Model):
    """Nachricht einer Ausgabestelle an die Verwaltung ohne Bezug zu einem Kunden (ADR 0140).
    Geht per Mail an die Tafel; die Verwaltung antwortet im Programm, die Antwort steht auf der
    Startseite der Ausgabestelle, bis dort jemand „gelesen“ klickt. Logik in
    ``apps/kunden/an_verwaltung.py``; erledigte werden nach ``AUFBEWAHREN_TAGE`` gelöscht."""

    AUFBEWAHREN_TAGE = 90

    stelle = models.ForeignKey("Ausgabestelle", null=True, blank=True, on_delete=models.SET_NULL,
                               related_name="+", verbose_name="Ausgabestelle")  # fmt: skip
    von = models.CharField("Von", max_length=150, blank=True)
    benutzer = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                 on_delete=models.SET_NULL, related_name="+",
                                 verbose_name="Geschrieben von")  # fmt: skip
    betreff = models.CharField("Betreff", max_length=200)
    text = models.TextField("Nachricht", max_length=2000)
    erstellt_am = models.DateTimeField("Geschrieben am", default=timezone.now)
    antwort = models.TextField("Antwort", max_length=2000, blank=True)
    antwort_von = models.CharField("Antwort von", max_length=150, blank=True)
    beantwortet_am = models.DateTimeField("Beantwortet am", null=True, blank=True)
    gelesen_am = models.DateTimeField("Antwort gelesen am", null=True, blank=True)
    gelesen_von = models.CharField("Antwort gelesen von", max_length=150, blank=True)
    erledigt_am = models.DateTimeField("Erledigt am", null=True, blank=True)
    erledigt_von = models.CharField("Erledigt von", max_length=150, blank=True)
    # Antwort auf eine Post der Verwaltung (ADR 0216); leer bei einer eigenen Nachricht
    rundschreiben = models.ForeignKey("Rundschreiben", null=True, blank=True,
                                      on_delete=models.SET_NULL, related_name="antworten",
                                      verbose_name="Antwort auf die Post")  # fmt: skip

    class Meta:
        verbose_name = "Nachricht an die Verwaltung"
        verbose_name_plural = "Nachrichten an die Verwaltung"
        ordering = ["-erstellt_am"]

    def __str__(self):
        return self.betreff


class Rundschreiben(models.Model):
    """Post der Verwaltung an eine oder mehrere Ausgabestellen (ADR 0142). Je Ausgabestelle ein
    ``PostEmpfang`` mit Lesestand; Logik in ``apps/kunden/eulenpost.py``."""

    AUFBEWAHREN_TAGE = 90

    betreff = models.CharField("Betreff", max_length=200)
    text = models.TextField("Nachricht", max_length=4000)
    wichtig = models.BooleanField("Wichtig", default=False, help_text=(
        "Legt bei der Ausgabestelle zusätzlich einen Hinweis über die Seite, bis jemand ihn "
        "als gelesen bestätigt."))  # fmt: skip
    von = models.CharField("Von", max_length=150, blank=True)
    benutzer = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                 on_delete=models.SET_NULL, related_name="+",
                                 verbose_name="Geschrieben von")  # fmt: skip
    erstellt_am = models.DateTimeField("Geschrieben am", default=timezone.now)

    class Meta:
        verbose_name = "Post an Ausgabestellen"
        verbose_name_plural = "Post an Ausgabestellen"
        ordering = ["-erstellt_am"]

    def __str__(self):
        return self.betreff


class PostEmpfang(models.Model):
    """Eine Ausgabestelle als Empfängerin eines Rundschreibens, mit Lesestand."""

    rundschreiben = models.ForeignKey(Rundschreiben, on_delete=models.CASCADE,
                                      related_name="empfaenge")  # fmt: skip
    stelle = models.ForeignKey("Ausgabestelle", on_delete=models.CASCADE, related_name="+",
                               verbose_name="Ausgabestelle")  # fmt: skip
    gelesen_am = models.DateTimeField("Gelesen am", null=True, blank=True)
    gelesen_von = models.CharField("Gelesen von", max_length=150, blank=True)

    class Meta:
        verbose_name = "Empfang der Post"
        verbose_name_plural = "Empfang der Post"
        constraints = [models.UniqueConstraint(fields=["rundschreiben", "stelle"],
                                               name="post_einmal_je_stelle")]  # fmt: skip

    def __str__(self):
        return f"{self.rundschreiben} → {self.stelle}"


def verwaiste_notizen_loeschen() -> int:
    """Notizen zu Kundennummern, die es nicht mehr gibt, und Krankmeldungen, sobald der Kunde
    seit dem Beginn wieder abgeholt hat (ADR 0075). Nie allein, weil das Ende vorbei ist: Bis der
    Kunde wieder kommt, muss sichtbar bleiben, dass er entschuldigt gefehlt hat."""
    vorhanden = Haushalt.objects.values("kundennummer")
    weg = notizen_in_papierkorb(Notiz.objects.exclude(kundennummer__in=vorhanden))
    abgeholt = Abholung.objects.filter(
        haushalt__kundennummer=models.OuterRef("kundennummer"),
        datum__gte=models.OuterRef("krank_von"),
    )
    # … und Notizen mit Verfallstag, z. B. „Neuer Ausweis ist gedruckt“ (in derselben Abfrage)
    weg += notizen_in_papierkorb(
        Notiz.objects.filter(
            (models.Q(krank_von__isnull=False) & models.Exists(abgeholt))
            | models.Q(loeschen_am__lte=timezone.localdate())
        )
    )
    return weg


def notizen_in_papierkorb(notizen) -> int:
    """Automatisch gelöschte Notizen still in den Papierkorb (wiederherstellbar, solange der
    Papierkorb sie aufbewahrt, ohne als „neu“ zu zählen)."""
    from apps.core import papierkorb

    anzahl = 0
    for n in notizen:
        papierkorb.loeschen(None, "Notiz", f"{n.text[:60]} (Haushalt {n.kundennummer})", n,
                            recht="kunden.notizen_loeschen", kundennummer=n.kundennummer,
                            still=True, von="automatisch")  # fmt: skip
        anzahl += 1
    return anzahl


class Dokumentart(models.Model):
    """Art eines Dokuments zum Haushalt mit eigener Aufbewahrungsfrist (ADR 0030)."""

    bezeichnung = models.CharField("Bezeichnung", max_length=100, unique=True)
    aufbewahren_monate = models.PositiveSmallIntegerField(
        "Aufbewahren (Monate)",
        default=24,
        validators=[MinValueValidator(1), MaxValueValidator(240)],
        help_text="Gezählt ab dem Dokumentdatum, ohne Datum ab dem Hochladen. Danach wird das "
        "Dokument automatisch gelöscht.",
    )
    aktiv = models.BooleanField("Aktiv", default=True)

    class Meta:
        verbose_name = "Dokumentart"
        verbose_name_plural = "Dokumentarten"
        ordering = ["bezeichnung"]

    def __str__(self):
        return self.bezeichnung


class HaushaltDokument(models.Model):
    """Dokument zu einem Haushalt, verschlüsselt unter MEDIA_ROOT/privat/ (ADR 0030).

    Hängt an der Kundennummer, damit es einen Import übersteht; gelöscht wird es nach der Frist
    seiner Dokumentart.
    """

    ORDNER = "kunden-dokumente"
    PRIVATDATEI = (ORDNER, "datei")  # Papierkorb (ADR 0073)

    kundennummer = models.CharField("Kundennummer", max_length=20, db_index=True)
    art = models.ForeignKey(Dokumentart, verbose_name="Dokumentart", on_delete=models.PROTECT)
    titel = models.CharField("Titel", max_length=200)
    datum = models.DateField("Dokumentdatum", null=True, blank=True)
    datei = models.CharField(max_length=200, editable=False)
    typ = models.CharField(max_length=100, editable=False)
    groesse = models.PositiveIntegerField("Größe (Bytes)", default=0, editable=False)
    hochgeladen_am = models.DateTimeField("Hochgeladen am", default=timezone.now)
    hochgeladen_von = models.CharField("Hochgeladen von", max_length=150, blank=True)

    class Meta:
        verbose_name = "Dokument zum Haushalt"
        verbose_name_plural = "Dokumente zu Haushalten"
        ordering = ["-hochgeladen_am"]

    def __str__(self):
        return self.titel

    @property
    def loeschen_am(self) -> dt.date:
        """Erster Tag, an dem das Dokument nicht mehr aufbewahrt wird."""
        beginn = self.datum or timezone.localdate(self.hochgeladen_am)
        jahr, monat = divmod(beginn.month - 1 + self.art.aufbewahren_monate, 12)
        jahr, monat = beginn.year + jahr, monat + 1
        letzter = calendar.monthrange(jahr, monat)[1]
        return dt.date(jahr, monat, min(beginn.day, letzter))

    def loeschen(self) -> None:
        """Datei und Eintrag entfernen."""
        privatdateien.loeschen(self.ORDNER, self.datei)
        self.delete()


def abgelaufene_dokumente_loeschen(heute: dt.date | None = None) -> int:
    heute = heute or timezone.localdate()
    anzahl = 0
    with disable_auditlog():  # Fristablauf ist kein fachliches Ereignis je Datensatz
        for d in HaushaltDokument.objects.select_related("art"):
            if d.loeschen_am <= heute:
                d.loeschen()
                anzahl += 1
    return anzahl


class HaushaltEreignis(models.Model):
    """Eine Zeile der Historie eines Haushalts (ADR 0031), an der Kundennummer."""

    class Quelle(models.TextChoices):
        IMPORT = "import", "Import"
        AUFNAHME = "aufnahme", "Aufnahme"
        BEARBEITUNG = "bearbeitung", "Bearbeitung"
        AUTOMATIK = "automatik", "automatisch"

    kundennummer = models.CharField("Kundennummer", max_length=20, db_index=True)
    zeitpunkt = models.DateTimeField("Zeitpunkt", default=timezone.now, db_index=True)
    quelle = models.CharField("Quelle", max_length=12, choices=Quelle.choices)
    text = models.CharField("Änderung", max_length=300)
    von = models.CharField("Von", max_length=150, blank=True)

    class Meta:
        verbose_name = "Eintrag der Historie"
        verbose_name_plural = "Historie"
        ordering = ["-zeitpunkt", "-id"]

    def __str__(self):
        return f"{self.kundennummer}: {self.text}"


class Gruppenzeit(models.Model):
    """Von wann bis wann ein Kunde in einer Kundengruppe war (an der Kundennummer, übersteht den
    Import). Gepflegt von ``apps.kunden.gruppen.zeiten_abgleichen()``."""

    kundennummer = models.CharField("Kundennummer", max_length=20, db_index=True)
    kundengruppe = models.ForeignKey(Kundengruppe, on_delete=models.SET_NULL, null=True,
                                     blank=True, related_name="+")  # fmt: skip
    gruppe_name = models.CharField("Kundengruppe", max_length=100)
    von = models.DateField("von", null=True, blank=True,
                           help_text="Leer: schon vor der Einführung.")  # fmt: skip
    bis = models.DateField("bis", null=True, blank=True)
    grund = models.CharField("Grund für das Ende", max_length=200, blank=True)

    class Meta:
        verbose_name = "Zeit in einer Kundengruppe"
        verbose_name_plural = "Zeiten in Kundengruppen"
        ordering = ["-bis", "-von", "-pk"]
        indexes = [models.Index(fields=["kundennummer", "bis"])]

    def __str__(self):
        return f"{self.kundennummer} in {self.gruppe_name}"


def alte_historie_loeschen(heute: dt.date | None = None) -> int:
    heute = heute or timezone.localdate()
    jahre = KundenEinstellungen.laden().historie_aufbewahren_jahre
    try:
        tag = heute.replace(year=heute.year - jahre)
    except ValueError:  # 29. Februar
        tag = heute.replace(year=heute.year - jahre, day=28)
    grenze = timezone.make_aware(dt.datetime.combine(tag, dt.time()))
    return (HaushaltEreignis.objects.filter(zeitpunkt__lt=grenze).delete()[0]
            + Gruppenzeit.objects.filter(bis__lt=tag).delete()[0])  # fmt: skip


class AusweisVorlage(models.Model):
    """Gestaltung des Kundenausweises (Singleton, ADR 0027). Elemente siehe kunden.ausweis."""

    EINZIGE_ID = 1

    class Seitenformat(models.TextChoices):
        A4 = "a4", "A4 mit Schnittmarken (ein Ausweis je Blatt)"
        KARTE = "karte", "Kartengröße (für Kartendrucker)"

    name = models.CharField(
        "Ausweisname", max_length=100, default="Kundenausweis",
        help_text="z. B. „Tafelausweis Tafel Musterstadt“; als Element platzierbar.",
    )  # fmt: skip
    seitenformat = models.CharField(
        "Druck", max_length=5, choices=Seitenformat.choices, default=Seitenformat.A4
    )
    hintergrund = models.ImageField(
        "Hintergrundbild vorn", upload_to="oeffentlich/ausweis/", blank=True,
        help_text="PNG oder JPG, höchstens 2 MB; wird auf Kartengröße (85,6 × 54 mm) gestreckt.",
    )  # fmt: skip
    gruppe_termin_anhaengen = models.BooleanField(
        "Tag und Uhrzeit an den Gruppennamen anhängen", default=True,
        help_text="Hängt an die Kundengruppe auf dem Ausweis Wochentag und Uhrzeit an "
        "(z. B. „Zentrale · Mo, 12:30 Uhr“). Ausschalten, wenn der Gruppenname Tag und Uhrzeit "
        "schon enthält (z. B. „Zentrale Montag 12:30 Uhr“) – dann steht nur der Name da.",
    )  # fmt: skip
    rueckseite_aktiv = models.BooleanField("Rückseite drucken", default=False)
    hintergrund_rueckseite = models.ImageField(
        "Hintergrundbild hinten", upload_to="oeffentlich/ausweis/", blank=True
    )
    vorderseite = models.JSONField("Elemente vorn", default=list, blank=True)
    rueckseite = models.JSONField("Elemente hinten", default=list, blank=True)
    geaendert_am = models.DateTimeField("Geändert am", auto_now=True)

    class Meta:
        verbose_name = "Ausweis-Vorlage"
        verbose_name_plural = "Ausweis-Vorlage"

    def __str__(self):
        return f"Ausweis-Vorlage „{self.name}“"

    def save(self, *args, **kwargs):
        self.pk = self.EINZIGE_ID
        super().save(*args, **kwargs)

    @classmethod
    def laden(cls) -> "AusweisVorlage":
        vorlage, _ = cls.objects.get_or_create(pk=cls.EINZIGE_ID)
        return vorlage

    def elemente_vorne(self) -> list[dict]:
        from apps.kunden import ausweis

        return ausweis.elemente_pruefen(self.vorderseite) if self.vorderseite else (
            ausweis.standard())  # fmt: skip

    def elemente_hinten(self) -> list[dict]:
        """Rückseite: frei, ohne Pflicht-Elemente."""
        from apps.kunden import ausweis

        return [e for e in (ausweis.element_pruefen(r) for r in self.rueckseite or []) if e]


class Abholung(models.Model):
    """Eine Abholung. Wird nach der Aufbewahrungsfrist der Einstellungen gelöscht."""

    haushalt = models.ForeignKey(Haushalt, on_delete=models.CASCADE, related_name="abholungen")
    datum = models.DateField("Datum")
    uhrzeit = models.TimeField("Uhrzeit", null=True, blank=True)
    beitrag = models.DecimalField("Beitrag", max_digits=8, decimal_places=2, null=True, blank=True)
    ausgabestelle = models.ForeignKey(
        Ausgabestelle,
        verbose_name="Ausgabestelle",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    eingetragen_von = models.CharField("Eingetragen von", max_length=100, blank=True)
    erfasst_am = models.DateTimeField(
        "In bintafeln erfasst am",
        null=True,
        blank=True,
        help_text="Leer, wenn aus dem Import übernommen.",
    )
    nachgetragen = models.BooleanField(
        "Nachgetragen", default=False,
        help_text="Später eingetragen, z. B. von einer Papierliste (ADR 0091).",
    )  # fmt: skip

    class Meta:
        verbose_name = "Abholung"
        verbose_name_plural = "Abholungen"
        ordering = ["-datum", "-uhrzeit"]

    def __str__(self):
        return f"Abholung am {self.datum:%d.%m.%Y}"

    def save(self, *args, **kwargs):
        # Ohne Ausgabestelle (Einlass ohne gewählte Ausgabestelle, übernommene Besuche) gilt die
        # der Kundengruppe des Haushalts – sonst zählt die Statistik „ohne Ausgabestelle“.
        # Für einen früheren Tag zählt die Gruppe, in der der Kunde damals war (nachgetragene
        # Besuche nach einem Wechsel der Ausgabestelle).
        if self.ausgabestelle_id is None and self.haushalt_id:
            self.ausgabestelle_id = stelle_der_gruppe(self.haushalt_id, self.datum)
        super().save(*args, **kwargs)


def stelle_der_gruppe(haushalt_id, datum=None):
    """Ausgabestelle der Kundengruppe eines Haushalts (``None`` ohne Gruppe oder Stelle). Mit
    einem früheren ``datum``: die der Gruppe, in der der Haushalt an dem Tag war, soweit bekannt."""
    zeile = (
        Haushalt.objects.filter(pk=haushalt_id)
        .values_list("kundennummer", "kundengruppe__ausgabestelle")
        .first()
    )
    if zeile is None:
        return None
    if isinstance(datum, dt.date) and datum < timezone.localdate():
        from apps.kunden import gruppen

        damals = gruppen.stelle_am(zeile[0], datum)
        if damals is not None:
            return damals
    return zeile[1]


class Ausnahme(models.Model):
    """Erlaubt eine Abholung trotz Regel, z. B. außerhalb des eigenen Termins."""

    haushalt = models.ForeignKey(Haushalt, on_delete=models.CASCADE, related_name="ausnahmen")
    datum = models.DateField("Datum")
    begruendung = models.TextField("Begründung", blank=True)
    eingetragen_von = models.CharField("Eingetragen von", max_length=100, blank=True)
    erfasst_am = models.DateTimeField(
        "In bintafeln erfasst am",
        null=True,
        blank=True,
        help_text="Leer, wenn aus dem Import übernommen.",
    )

    class Meta:
        verbose_name = "Ausnahme"
        verbose_name_plural = "Ausnahmen"
        ordering = ["-datum"]

    def __str__(self):
        return f"Ausnahme am {self.datum:%d.%m.%Y}"


def abholfrist_beginn(heute: dt.date | None = None) -> dt.date:
    """Ältester Tag, an dem Abholungen und Ausnahmen noch aufbewahrt werden."""
    heute = heute or timezone.localdate()
    jahre = KundenEinstellungen.laden().abholungen_aufbewahren_jahre
    try:
        return heute.replace(year=heute.year - jahre)
    except ValueError:  # 29. Februar
        return heute.replace(year=heute.year - jahre, day=28)


def abgelaufene_abholungen_loeschen(heute: dt.date | None = None) -> int:
    """Löscht Abholungen und Ausnahmen, deren Aufbewahrungsfrist abgelaufen ist."""
    beginn = abholfrist_beginn(heute)
    anzahl = 0
    with disable_auditlog():  # Fristablauf ist kein fachliches Ereignis je Datensatz
        for modell in (Abholung, Ausnahme):
            anzahl += modell.objects.filter(datum__lt=beginn).delete()[0]
    return anzahl


class Zugriff(models.Model):
    """Wer hat wann die Detailseite welches Haushalts angesehen (Zugriffsprotokoll).

    Hängt an der Kundennummer, nicht am Datensatz, damit es einen Import übersteht.
    """

    zeitpunkt = models.DateTimeField("Zeitpunkt", default=timezone.now, db_index=True)
    benutzer = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="Benutzer", null=True, on_delete=models.SET_NULL
    )
    benutzername = models.CharField("Benutzername", max_length=150)
    kundennummer = models.CharField("Kundennummer", max_length=20, db_index=True)
    besondere_kategorie = models.BooleanField("Mit Angaben der besonderen Kategorie", default=False)
    export = models.BooleanField("Export der Kundenliste", default=False)

    class Meta:
        verbose_name = "Zugriff"
        verbose_name_plural = "Zugriffe"
        ordering = ["-zeitpunkt"]

    def __str__(self):
        return f"Zugriff auf {self.kundennummer} durch {self.benutzername}"


def abgelaufene_zugriffe_loeschen() -> int:
    tage = KundenEinstellungen.laden().zugriffe_aufbewahren_tage
    grenze = timezone.now() - dt.timedelta(days=tage)
    return Zugriff.objects.filter(zeitpunkt__lt=grenze).delete()[0]


class GeplanterWechsel(models.Model):
    """Geplante Verlegung eines Haushalts in eine andere Kundengruppe zu einem Stichtag – z. B.
    wenn eine Ausgabestelle schließt und ihre Kunden vorher auf andere Stellen verteilt werden
    (ADR 0118). Am Stichtag führt die tägliche Regel (``verlegung.anwenden``) den Wechsel aus.
    Je Haushalt gibt es höchstens einen offenen Plan."""

    haushalt = models.ForeignKey(Haushalt, on_delete=models.CASCADE,
                                 related_name="geplante_wechsel")  # fmt: skip
    ziel_gruppe = models.ForeignKey(
        Kundengruppe, on_delete=models.CASCADE, related_name="geplante_zugaenge",
        verbose_name="Neue Kundengruppe",
    )  # fmt: skip
    ab = models.DateField("Umzug ab")
    erledigt_am = models.DateField("Ausgeführt am", null=True, blank=True, editable=False)
    eingetragen_von = models.CharField("Eingetragen von", max_length=150, blank=True)
    eingetragen_am = models.DateTimeField("Eingetragen am", auto_now_add=True)
    # Am Stichtag „Neuen Ausweis drucken“ melden (genehmigter Wechselwunsch, ADR 0182)
    ausweis_melden = models.BooleanField("Neuen Ausweis melden", default=False)

    class Meta:
        verbose_name = "Geplanter Gruppenwechsel"
        verbose_name_plural = "Geplante Gruppenwechsel"
        ordering = ["ab", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["haushalt"],
                condition=models.Q(erledigt_am__isnull=True),
                name="ein_offener_wechsel_je_haushalt",
            )  # fmt: skip
        ]

    def __str__(self):
        return f"{self.haushalt.kundennummer} → {self.ziel_gruppe} ab {self.ab:%d.%m.%Y}"


def fristen_anwenden() -> int:
    """Löscht alles, dessen Aufbewahrungsfrist abgelaufen ist, und führt fällige Verlegungen aus
    und schließt fällige Ausgabestellen. Liefert die Anzahl."""
    from apps.kunden import verlegung

    return (
        abgelaufene_abholungen_loeschen()
        + abgelaufene_zugriffe_loeschen()
        + verwaiste_notizen_loeschen()
        + abgelaufene_dokumente_loeschen()
        + alte_historie_loeschen()
        + alte_nachrichten_loeschen()
        + verlegung.anwenden()
        + verlegung.stellen_schliessen()
        + verlegung.maxima_anwenden()
        + alte_wechselwuensche_loeschen()
        + _wechsel_notizen()
        + _gruppenregel()
        + _verstorbene()
    )


def alte_wechselwuensche_loeschen() -> int:
    """Entschiedene Wechselwünsche nach 90 Tagen (ADR 0173)."""
    grenze = timezone.now() - dt.timedelta(days=Wechselwunsch.AUFBEWAHREN_TAGE)
    return Wechselwunsch.objects.filter(entschieden_am__lt=grenze).delete()[0]


def alte_nachrichten_loeschen() -> int:
    grenze = timezone.now() - dt.timedelta(days=Nachricht.AUFBEWAHREN_TAGE)
    weg = Nachricht.objects.filter(erledigt_am__lt=grenze).delete()[0]
    grenze = timezone.now() - dt.timedelta(days=StellenNachricht.AUFBEWAHREN_TAGE)
    weg += StellenNachricht.objects.filter(erledigt_am__lt=grenze).delete()[0]
    grenze = timezone.now() - dt.timedelta(days=Ausweisdruck.AUFBEWAHREN_TAGE)
    weg += Ausweisdruck.objects.filter(gedruckt_am__lt=grenze).delete()[0]
    # Post an Ausgabestellen: wenn alle gelesen haben und die Frist seit dem Schreiben um ist
    grenze = timezone.now() - dt.timedelta(days=Rundschreiben.AUFBEWAHREN_TAGE)
    alt = Rundschreiben.objects.filter(erstellt_am__lt=grenze).exclude(
        empfaenge__gelesen_am__isnull=True
    )
    return weg + alt.delete()[0]


def _wechsel_notizen() -> int:
    from apps.kunden import wechsel

    return notizen_in_papierkorb(wechsel.erledigte_notizen())


def _gruppenregel() -> int:
    from apps.kunden import gruppen

    return gruppen.regel_anwenden()


def _verstorbene() -> int:
    from apps.kunden import status

    return status.verstorbene_entfernen()


class ImportVorbereitung(models.Model):
    """Geprüfte Importdaten bis zur Bestätigung. Wird spätestens nach einer Stunde gelöscht."""

    GUELTIG = dt.timedelta(hours=1)

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    erstellt_von = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    erstellt_am = models.DateTimeField(default=timezone.now)
    dateien = models.JSONField(default=list)
    pruefsumme = models.CharField(max_length=64)
    daten = models.JSONField()
    bericht = models.JSONField(default=list)

    class Meta:
        verbose_name = "Import in Vorbereitung"
        verbose_name_plural = "Importe in Vorbereitung"

    def __str__(self):
        return f"Import in Vorbereitung vom {timezone.localtime(self.erstellt_am):%d.%m.%Y %H:%M}"

    @property
    def abgelaufen(self) -> bool:
        return timezone.now() - self.erstellt_am > self.GUELTIG

    @classmethod
    def abgelaufene_loeschen(cls) -> int:
        anzahl, _ = cls.objects.filter(erstellt_am__lt=timezone.now() - cls.GUELTIG).delete()
        return anzahl


class ImportLauf(models.Model):
    """Protokoll eines durchgeführten Imports, ohne Inhalte."""

    zeitpunkt = models.DateTimeField("Zeitpunkt", default=timezone.now)
    benutzer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="Durchgeführt von",
        null=True,
        on_delete=models.SET_NULL,
    )
    dateien = models.JSONField("Dateien", default=list)
    pruefsumme = models.CharField("Prüfsumme (SHA-256)", max_length=64)
    anzahl_haushalte = models.PositiveIntegerField("Haushalte", default=0)
    anzahl_personen = models.PositiveIntegerField("Personen", default=0)
    anzahl_abholer = models.PositiveIntegerField("Abholberechtigte", default=0)
    anzahl_sperren = models.PositiveIntegerField("Sperren", default=0)
    anzahl_bemerkungen = models.PositiveIntegerField("Anmerkungen", default=0)
    anzahl_abholungen = models.PositiveIntegerField("Abholungen", default=0)
    anzahl_ausnahmen = models.PositiveIntegerField("Ausnahmen", default=0)
    anzahl_buchungen = models.PositiveIntegerField("Kontobuchungen", default=0)
    anzahl_warnungen = models.PositiveIntegerField("Warnungen", default=0)
    art = models.CharField("Art", max_length=20, default="vollaustausch",
                           choices=[("vollaustausch", "Vollaustausch"), ("neu", "nur neue"),
                                    ("aktualisieren", "ergänzt und aktualisiert")])  # fmt: skip

    class Meta:
        verbose_name = "Import"
        verbose_name_plural = "Importe"
        ordering = ["-zeitpunkt"]

    def __str__(self):
        return f"Import vom {timezone.localtime(self.zeitpunkt):%d.%m.%Y %H:%M}"


for modell in (
    KundenEinstellungen,
    Zusatzfeld,
    Ausgabestelle,
    Kundengruppe,
    Einkommensart,
    Haushalt,
    Abholer,
    Sperre,
    Bemerkung,
    Notiz,
    NotizVorlage,
    AusweisVorlage,
    Abholung,
    Ausnahme,
    ImportLauf,
    Dokumentart,
    AusgabestelleZeit,
    AusgabestelleKontakt,
):
    auditlog.register(modell)
auditlog.register(Person, exclude_fields=["such_name"])  # such_name ist abgeleitet
auditlog.register(HaushaltDokument, exclude_fields=["datei"])
auditlog.register(Nachricht)
auditlog.register(Ausweisdruck)
auditlog.register(StellenNachricht)
auditlog.register(Rundschreiben)
auditlog.register(PostEmpfang)
auditlog.register(GeplanterWechsel)
auditlog.register(Wechselwunsch, exclude_fields=["angebot_schluessel"])
