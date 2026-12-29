"""Ausgabe (Modul 4): Einstellungen für Einlass und Ampel. Fachliche Grundlage:
docs/fachkonzept.md, Entscheidung: docs/adr/0013-empfang-erfasst-abholungen.md."""

import datetime as dt
from decimal import Decimal

from auditlog.registry import auditlog
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from apps.kunden.models import Abholung, Ausgabestelle, Haushalt, Kundengruppe


def _betrag(name):
    return models.DecimalField(
        name,
        max_digits=6,
        decimal_places=2,
        default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0"))],
    )


class AusgabeEinstellungen(models.Model):
    """Einstellungen der Ausgabe je Tafel (Singleton)."""

    EINZIGE_ID = 1

    class Zeitraum(models.TextChoices):
        WOCHE = "woche", "Kalenderwoche (Montag bis Sonntag)"
        VIERZEHN_TAGE = "14_tage", "14 Tage (heute und die 13 Tage davor)"
        MONAT = "monat", "Kalendermonat"

    max_je_tag = models.PositiveSmallIntegerField(
        "Höchstens … Abholungen am selben Tag",
        default=1,
        validators=[MaxValueValidator(20)],
        help_text="1 = einmal am Tag. 0 = beliebig oft (mehrfaches Abholen erlaubt).",
    )
    max_abholungen = models.PositiveSmallIntegerField(
        "Höchstens … Abholungen",
        default=1,
        validators=[MaxValueValidator(31)],
        help_text="0 = keine Höchstzahl je Zeitraum.",
    )
    zeitraum = models.CharField(
        "je Zeitraum", max_length=10, choices=Zeitraum.choices, default=Zeitraum.WOCHE
    )
    nicht_dran_rot = models.BooleanField(
        "„Heute nicht dran“ verhindert die Abholung",
        default=True,
        help_text="Ein: rot (nur mit Ausnahme). Aus: gelb, nur ein Hinweis.",
    )
    vorwarnung_wochen = models.PositiveSmallIntegerField(
        "Vorwarnung vor Ablauf des Ausweises (Wochen)",
        default=5,
        validators=[MaxValueValidator(52)],
        help_text="So viele Wochen vor Ablauf des Ausweises zeigt die Ampel gelb. 0 = keine "
        "Vorwarnung.",
    )
    zahlt_ab_alter = models.PositiveSmallIntegerField(
        "Beitrag zahlen Personen ab … Jahren",
        default=18,
        validators=[MaxValueValidator(99)],
        help_text="Personen ohne Geburtsdatum zahlen mit.",
    )
    beitrag_je_person = models.DecimalField(
        "Beitrag je zahlender Person (Euro)",
        max_digits=6,
        decimal_places=2,
        default=Decimal("1.50"),
        validators=[MinValueValidator(Decimal("0"))],
    )
    beitrag_hoechstens = models.DecimalField(
        "Höchstens je Haushalt (Euro)",
        max_digits=6,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0"))],
        help_text="Mehr als diesen Betrag zahlt ein Haushalt für seine zahlenden Personen nicht – "
        "z. B. 1,50 € je Person, aber höchstens 3,00 €. Leer = kein Höchstbetrag, jede zahlende "
        "Person zählt. Zusatzbeiträge kommen dazu.",
    )
    zusatzbeitraege = models.BooleanField(
        "Zusatzbeiträge berechnen",
        default=False,
        help_text="Nur wenn eingeschaltet, kommen die drei folgenden Beträge dazu.",
    )
    beitrag_je_abholung = _betrag("Zusatz: je Abholung (Euro)")
    beitrag_je_erwachsenem = _betrag("Zusatz: je Erwachsenem (Euro)")
    beitrag_je_kind = _betrag("Zusatz: je Kind (Euro)")
    kontostand_anzeigen = models.BooleanField("Kontostand am Einlass anzeigen", default=True)
    # Was der Einlass zeigt (je Tafel einstellbar, Fachkonzept Modul 4)
    einlass_haushaltsgroesse = models.BooleanField(
        "Einlass zeigt: Haushaltsgröße (Erwachsene/Kinder)", default=True
    )
    einlass_geburtsdaten = models.BooleanField(
        "Einlass zeigt: Geburtsdaten der Personen", default=True
    )
    einlass_abholer = models.BooleanField("Einlass zeigt: Abholberechtigte", default=True)
    einlass_anschrift = models.BooleanField(
        "Einlass zeigt: Anschrift",
        default=False,
        help_text="Nur einschalten, wenn der Einlass sie braucht (Datensparsamkeit).",
    )
    einlass_sperren = models.BooleanField(
        "Einlass zeigt: aktive Sperren mit Begründung",
        default=True,
        help_text="Aus: Die Ampel nennt nur „gesperrt“, ohne Begründung.",
    )
    einlass_abholungen = models.BooleanField("Einlass zeigt: letzte Abholungen", default=True)
    einlass_gruppenfarbe = models.BooleanField(
        "Einlass zeigt: Farbe der Kundengruppe", default=True
    )
    anschreiben_erlaubt = models.BooleanField(
        "Anschreiben erlauben",
        default=False,
        help_text="Abholung ohne Zahlung; der Kontostand darf dann negativ werden.",
    )
    meldungstexte = models.JSONField(
        "Eigene Texte der Ampel", default=dict, blank=True,
        help_text="Je Art der Meldung (ampel.MELDUNGEN); leer = Standardtext.",
    )  # fmt: skip
    buchungen_aufbewahren_jahre = models.PositiveSmallIntegerField(
        "Kontobuchungen aufbewahren (Jahre)",
        default=10,
        validators=[MinValueValidator(1), MaxValueValidator(30)],
        help_text="Für die Kasse. Nach Ablauf der Frist für Abholungen werden Buchungen "
        "anonymisiert (ohne Kundennummer), nach dieser Frist gelöscht. Bitte mit der "
        "Kassenführung des Vereins abstimmen.",
    )

    class Meta:
        verbose_name = "Einstellungen Ausgabe"
        verbose_name_plural = "Einstellungen Ausgabe"

    def __str__(self):
        return "Einstellungen Ausgabe"

    def save(self, *args, **kwargs):
        self.pk = self.EINZIGE_ID
        super().save(*args, **kwargs)

    @classmethod
    def laden(cls) -> "AusgabeEinstellungen":
        einstellungen, _ = cls.objects.get_or_create(pk=cls.EINZIGE_ID)
        return einstellungen

    def beitrag(self, zahlende: int, erwachsene: int = 0, kinder: int = 0) -> Decimal:
        """Zahlende Personen × Beitrag, höchstens ``beitrag_hoechstens`` (leer = ohne Grenze);
        Zusatzbeiträge nur, wenn eingeschaltet, und über den Höchstbetrag hinaus."""
        summe = zahlende * self.beitrag_je_person
        if self.beitrag_hoechstens is not None:
            summe = min(summe, self.beitrag_hoechstens)
        if self.zusatzbeitraege:
            summe += (
                self.beitrag_je_abholung
                + erwachsene * self.beitrag_je_erwachsenem
                + kinder * self.beitrag_je_kind
            )
        return summe

    def beitrag_fuer(self, haushalt, heute, kind_bis_alter: int, frei_beachten=True,
                     stelle=None) -> Decimal:  # fmt: skip
        """Beitrag eines Haushalts an einem Tag; in beitragsfreien Zeiträumen 0. ``stelle``: die
        Ausgabestelle, an der abgeholt wird (am Einlass gewählt); sonst die der Kundengruppe."""
        if frei_beachten and BeitragsfreierZeitraum.am(heute, stelle_von(haushalt, stelle)):
            return Decimal("0.00")
        zahlende, _ = haushalt.groesse(self.zahlt_ab_alter, heute)
        erwachsene, kinder = haushalt.groesse(kind_bis_alter, heute)
        return self.beitrag(zahlende, erwachsene, kinder)


def stelle_von(haushalt, stelle=None):
    """Welche Ausgabestelle für einen Haushalt zählt: die am Einlass gewählte, sonst die der
    Kundengruppe."""
    if stelle is not None:
        return stelle
    gruppe = haushalt.kundengruppe
    return gruppe.ausgabestelle if gruppe else None


class BeitragsfreierZeitraum(models.Model):
    """In diesem Zeitraum zahlen Kunden keinen Beitrag (z. B. vor Weihnachten)."""

    bezeichnung = models.CharField("Bezeichnung", max_length=100, help_text="z. B. Weihnachten")
    von = models.DateField("Von")
    bis = models.DateField("Bis einschließlich")
    ausgabestellen = models.ManyToManyField(
        Ausgabestelle, blank=True, related_name="+", verbose_name="Ausgabestellen",
        help_text="Nur an diesen Ausgabestellen. Nichts angehakt = an allen Ausgabestellen.",
    )  # fmt: skip

    class Meta:
        verbose_name = "Beitragsfreier Zeitraum"
        verbose_name_plural = "Beitragsfreie Zeiträume"
        ordering = ["-von"]

    def __str__(self):
        return f"{self.bezeichnung}: {self.von:%d.%m.%Y} bis {self.bis:%d.%m.%Y}"

    def clean(self):
        from django.core.exceptions import ValidationError

        if self.von and self.bis and self.bis < self.von:
            raise ValidationError({"bis": "„Bis“ darf nicht vor „Von“ liegen."})

    @property
    def aktiv(self) -> bool:
        """Für die Listenansicht: vergangene Zeiträume gelten als inaktiv."""
        return self.bis >= timezone.localdate()

    def gilt_an(self, stelle) -> bool:
        """Ohne Auswahl an allen Ausgabestellen; ist die Ausgabestelle nicht bekannt, nur
        Zeiträume für alle."""
        stellen = {s.pk for s in self.ausgabestellen.all()}
        return not stellen or (stelle is not None and stelle.pk in stellen)

    def wo(self) -> str:
        """Für die Listenansicht: „alle“ oder die Namen der Ausgabestellen."""
        if not self.pk:
            return "alle"
        return ", ".join(s.name for s in self.ausgabestellen.all()) or "alle"

    @classmethod
    def am(cls, tag, stelle=None) -> "BeitragsfreierZeitraum | None":
        """Der beitragsfreie Zeitraum an diesem Tag, der an der Ausgabestelle gilt."""
        zeitraeume = cls.objects.filter(von__lte=tag, bis__gte=tag).prefetch_related(
            "ausgabestellen"
        )
        return next((z for z in zeitraeume if z.gilt_an(stelle)), None)


class Schliesszeit(models.Model):
    """Eine Ausgabestelle hat in diesem Zeitraum geschlossen, z. B. Sommerpause oder zwischen
    den Jahren (ADR 0144). Die Tage zählen im Vorauszahlungs-Vorschlag nicht mit, und der
    Einlass weist darauf hin."""

    ausgabestelle = models.ForeignKey(
        Ausgabestelle, on_delete=models.CASCADE, related_name="schliesszeiten",
        verbose_name="Ausgabestelle",
    )  # fmt: skip
    bezeichnung = models.CharField("Bezeichnung", max_length=100, blank=True,
                                   help_text="z. B. Sommerpause")  # fmt: skip
    von = models.DateField("Von")
    bis = models.DateField("Bis einschließlich")

    class Meta:
        verbose_name = "Schließzeit"
        verbose_name_plural = "Schließzeiten"
        ordering = ["-von", "ausgabestelle__name"]

    def __str__(self):
        name = f" ({self.bezeichnung})" if self.bezeichnung else ""
        return f"{self.ausgabestelle}: {self.von:%d.%m.%Y} bis {self.bis:%d.%m.%Y}{name}"

    def clean(self):
        from django.core.exceptions import ValidationError

        if self.von and self.bis and self.bis < self.von:
            raise ValidationError({"bis": "„Bis“ darf nicht vor „Von“ liegen."})

    @property
    def aktiv(self) -> bool:
        """Für die Listenansicht: vergangene Schließzeiten gelten als inaktiv."""
        return self.bis >= timezone.localdate()

    @property
    def laeuft(self) -> bool:
        return self.von <= timezone.localdate() <= self.bis

    @classmethod
    def am(cls, stelle, tag) -> "Schliesszeit | None":
        """Die Schließzeit der Ausgabestelle an diesem Tag."""
        if stelle is None:
            return None
        return cls.objects.filter(ausgabestelle=stelle, von__lte=tag, bis__gte=tag).first()

    @classmethod
    def tage(cls, stelle, von, bis) -> set:
        """Alle geschlossenen Tage der Ausgabestelle zwischen ``von`` und ``bis``."""
        geschlossen = set()
        if stelle is None:
            return geschlossen
        for z in cls.objects.filter(ausgabestelle=stelle, von__lte=bis, bis__gte=von):
            tag = max(z.von, von)
            while tag <= min(z.bis, bis):
                geschlossen.add(tag)
                tag += dt.timedelta(days=1)
        return geschlossen

    @classmethod
    def hinweis(cls, stelle, heute, vorlauf_tage: int = 14) -> "Schliesszeit | None":
        """Die laufende oder die nächste Schließzeit, die in den nächsten Tagen beginnt."""
        if stelle is None:
            return None
        return (cls.objects.filter(ausgabestelle=stelle, bis__gte=heute,
                                   von__lte=heute + dt.timedelta(days=vorlauf_tage))
                .order_by("von").first())  # fmt: skip


auditlog.register(AusgabeEinstellungen)
auditlog.register(Schliesszeit)


class Buchung(models.Model):
    """Eine Buchung im Kundenkonto. Auswirkung auf den Kontostand: haben − soll.

    ``bar`` ist das dabei bar eingenommene Geld (für die Kasse). Die Buchung hängt zusätzlich an
    der Kundennummer, damit die Kasse einen Neuimport des Kundenstamms übersteht (ADR 0014).
    """

    class Art(models.TextChoices):
        ABHOLUNG = "abholung", "Abholung"
        EINZAHLUNG = "einzahlung", "Einzahlung"
        KORREKTUR = "korrektur", "Korrektur"

    class Zahlweise(models.TextChoices):
        GUTHABEN = "guthaben", "aus Guthaben, Rest bar"
        BAR = "bar", "alles bar"
        ANSCHREIBEN = "anschreiben", "anschreiben"

    haushalt = models.ForeignKey(
        Haushalt, null=True, blank=True, on_delete=models.SET_NULL, related_name="buchungen"
    )
    kundennummer = models.CharField("Kundennummer", max_length=20, blank=True)
    datum = models.DateField("Datum", default=timezone.localdate, db_index=True)
    zeitpunkt = models.DateTimeField("Zeitpunkt", default=timezone.now)
    art = models.CharField("Art", max_length=12, choices=Art.choices)
    zahlweise = models.CharField("Zahlweise", max_length=12, choices=Zahlweise.choices, blank=True)
    soll = models.DecimalField("Soll", max_digits=8, decimal_places=2, default=Decimal("0.00"))
    haben = models.DecimalField("Haben", max_digits=8, decimal_places=2, default=Decimal("0.00"))
    bar = models.DecimalField(
        "Bar eingenommen", max_digits=8, decimal_places=2, default=Decimal("0.00")
    )
    abholung = models.OneToOneField(
        Abholung, null=True, blank=True, on_delete=models.SET_NULL, related_name="buchung"
    )
    ausgabestelle = models.ForeignKey(
        Ausgabestelle, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    bemerkung = models.CharField("Anmerkung", max_length=200, blank=True)
    eingetragen_von = models.CharField("Eingetragen von", max_length=100, blank=True)
    importiert = models.BooleanField(
        "Aus dem Import", default=False,
        help_text="Aus buchungen.csv übernommen (ADR 0078); ein Vollaustausch ersetzt nur diese.",
    )  # fmt: skip

    class Meta:
        verbose_name = "Buchung"
        verbose_name_plural = "Buchungen"
        ordering = ["-zeitpunkt"]

    def __str__(self):
        return f"{self.get_art_display()} vom {self.datum:%d.%m.%Y}"

    @property
    def wirkung(self) -> Decimal:
        """Veränderung des Kontostands."""
        return self.haben - self.soll


auditlog.register(Buchung)

auditlog.register(BeitragsfreierZeitraum)


class Sonderausgabe(models.Model):
    """Zusätzliche Ausgabe – so heißt sie in der Oberfläche; im Code bleibt „Sonderausgabe“
    (ADR 0072): An diesem Tag sind an der Ausgabestelle genau die
    gewählten Kunden dran – die Kundengruppen eines Wochentags und/oder einzelne Kundengruppen –,
    die regulären Kunden des Tages nicht. Regeln in ``apps/ausgabe/ausgabetag.py``."""

    TAGE = [("Mo", "Montag"), ("Di", "Dienstag"), ("Mi", "Mittwoch"), ("Do", "Donnerstag"),
            ("Fr", "Freitag"), ("Sa", "Samstag"), ("So", "Sonntag")]  # fmt: skip

    datum = models.DateField("Datum")
    ausgabestelle = models.ForeignKey(
        Ausgabestelle,
        on_delete=models.CASCADE,
        related_name="sonderausgaben",
        verbose_name="Ausgabestelle",
    )
    wie_wochentag = models.CharField(
        "Kunden vom Wochentag", max_length=2, blank=True, choices=TAGE,
        help_text="Alle Kundengruppen dieser Ausgabestelle mit diesem Ausgabetag.",
    )  # fmt: skip
    kundengruppen = models.ManyToManyField(
        Kundengruppe, blank=True, related_name="+", verbose_name="Einzelne Kundengruppen",
        help_text="Zusätzlich oder statt des Wochentags; auch mehrere.",
    )  # fmt: skip
    anmerkung = models.CharField("Anmerkung", max_length=100, blank=True,
                                 help_text="z. B. Weihnachtsausgabe")  # fmt: skip

    class Meta:
        verbose_name = "Zusätzliche Ausgabe"
        verbose_name_plural = "Zusätzliche Ausgaben"
        ordering = ["-datum", "ausgabestelle__name"]
        constraints = [models.UniqueConstraint(fields=["datum", "ausgabestelle"],
                                               name="sonderausgabe_je_tag_und_stelle")]  # fmt: skip

    def __str__(self):
        return f"{self.datum:%d.%m.%Y} {self.ausgabestelle}"

    def wer(self) -> str:
        """z. B. „Kunden vom Donnerstag + Gruppe B, Gruppe C“."""
        teile = [f"Kunden vom {self.get_wie_wochentag_display()}"] if self.wie_wochentag else []
        if self.pk:
            teile += [g.name for g in self.kundengruppen.all()]
        return " + ".join(teile) or "niemand gewählt"

    @property
    def aktiv(self) -> bool:
        """Für die Listenansicht: vergangene Sonderausgaben gelten als inaktiv."""
        return self.datum >= timezone.localdate()


auditlog.register(Sonderausgabe, m2m_fields={"kundengruppen"})


class Sonderaktion(models.Model):
    """Aktion neben der normalen Ausgabe, z. B. Gutscheine vor Weihnachten (ADR 0032)."""

    class Menge(models.TextChoices):
        EINMAL = "einmal", "einmal je Haushalt"
        JE_KIND = "je_kind", "einmal je Kind"
        JE_PERSON = "je_person", "einmal je Person"

    bezeichnung = models.CharField(
        "Bezeichnung", max_length=100, help_text="z. B. Weihnachtsgutschein"
    )
    von = models.DateField("Von")
    bis = models.DateField("Bis einschließlich")
    beschreibung = models.CharField(
        "Hinweis für den Einlass", max_length=300, blank=True,
        help_text="Erscheint am Einlass, z. B. „Gutschein nur gegen Unterschrift ausgeben“.",
    )  # fmt: skip
    menge = models.CharField(
        "Wie viel je Haushalt", max_length=10, choices=Menge.choices, default=Menge.EINMAL
    )
    nur_mit_kindern = models.BooleanField(
        "Nur Haushalte mit Kindern",
        default=False,
        help_text="Kinder bis zum Alter aus „Kunden → Einstellungen → Kundenstamm und "
        "Zusatzfelder → Kind bis“.",
    )

    ausgabestellen = models.ManyToManyField(
        Ausgabestelle, blank=True, related_name="+", verbose_name="Ausgabestellen",
        help_text="Nur an diesen Ausgabestellen. Nichts angehakt = an allen Ausgabestellen.",
    )  # fmt: skip

    class Meta:
        verbose_name = "Sonderaktion"
        verbose_name_plural = "Sonderaktionen"
        ordering = ["-von", "bezeichnung"]

    def __str__(self):
        return self.bezeichnung

    def clean(self):
        from django.core.exceptions import ValidationError

        if self.von and self.bis and self.bis < self.von:
            raise ValidationError({"bis": "„Bis“ darf nicht vor „Von“ liegen."})

    def laeuft(self, tag) -> bool:
        return self.von <= tag <= self.bis

    def gilt_an(self, stelle) -> bool:
        """Läuft die Aktion an dieser Ausgabestelle? Ohne Auswahl an allen; ist die
        Ausgabestelle nicht bekannt, nur Aktionen für alle."""
        stellen = {s.pk for s in self.ausgabestellen.all()}
        return not stellen or (stelle is not None and stelle.pk in stellen)


class SonderaktionAuswahl(models.Model):
    """Wahlmöglichkeit einer Sonderaktion, z. B. „Spielzeug“ oder „Kleidung“."""

    aktion = models.ForeignKey(Sonderaktion, on_delete=models.CASCADE, related_name="auswahl")
    bezeichnung = models.CharField("Bezeichnung", max_length=100)
    reihenfolge = models.PositiveSmallIntegerField("Reihenfolge", default=0)

    class Meta:
        verbose_name = "Auswahl einer Sonderaktion"
        verbose_name_plural = "Auswahl von Sonderaktionen"
        ordering = ["reihenfolge", "pk"]

    def __str__(self):
        return self.bezeichnung


class Teilnahme(models.Model):
    """Ein Haushalt hat bei einer Sonderaktion etwas erhalten. Hängt an der Kundennummer."""

    aktion = models.ForeignKey(Sonderaktion, on_delete=models.CASCADE, related_name="teilnahmen")
    kundennummer = models.CharField("Kundennummer", max_length=20, db_index=True)
    auswahl = models.ForeignKey(
        SonderaktionAuswahl, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="teilnahmen", verbose_name="Auswahl",
    )  # fmt: skip
    menge = models.PositiveSmallIntegerField("Menge", default=1)
    zeitpunkt = models.DateTimeField("Zeitpunkt", default=timezone.now)
    ausgabestelle = models.ForeignKey(
        Ausgabestelle, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    eingetragen_von = models.CharField("Eingetragen von", max_length=100, blank=True)

    class Meta:
        verbose_name = "Teilnahme"
        verbose_name_plural = "Teilnahmen"
        ordering = ["-zeitpunkt"]
        constraints = [
            models.UniqueConstraint(
                fields=["aktion", "kundennummer"], name="teilnahme_einmal_je_haushalt"
            )
        ]

    def __str__(self):
        return f"{self.aktion}: {self.kundennummer}"


auditlog.register(Sonderaktion)
auditlog.register(SonderaktionAuswahl)
auditlog.register(Teilnahme)


class Korrekturwunsch(models.Model):
    """Bitte vom Einlass, eine Buchung zurückzunehmen; entscheiden Admin oder berechtigte Rolle
    (ADR 0035). Hängt an der Kundennummer."""

    class Art(models.TextChoices):
        ABHOLUNG = "abholung", "Abholung"
        ZAHLUNG = "zahlung", "Zahlung"
        TEILNAHME = "teilnahme", "Sonderaktion"

    class Status(models.TextChoices):
        OFFEN = "offen", "offen"
        ZURUECKGENOMMEN = "zurueckgenommen", "zurückgenommen"
        ABGELEHNT = "abgelehnt", "abgelehnt"

    art = models.CharField("Was", max_length=10, choices=Art.choices)
    objekt_id = models.PositiveIntegerField("Datensatz")
    kundennummer = models.CharField("Kundennummer", max_length=20, db_index=True)
    beschreibung = models.CharField("Beschreibung", max_length=200)
    grund = models.CharField("Grund", max_length=100)
    anmerkung = models.CharField("Anmerkung", max_length=300, blank=True)
    erstellt_am = models.DateTimeField("Beantragt am", default=timezone.now)
    erstellt_von = models.CharField("Beantragt von", max_length=150)
    status = models.CharField(
        "Status", max_length=16, choices=Status.choices, default=Status.OFFEN, db_index=True
    )
    entschieden_am = models.DateTimeField("Entschieden am", null=True, blank=True)
    entschieden_von = models.CharField("Entschieden von", max_length=150, blank=True)
    antwort = models.CharField("Antwort", max_length=300, blank=True)

    class Meta:
        verbose_name = "Korrekturwunsch"
        verbose_name_plural = "Korrekturwünsche"
        ordering = ["-erstellt_am"]

    def __str__(self):
        return f"{self.get_art_display()} {self.kundennummer}: {self.grund}"


auditlog.register(Korrekturwunsch)


class Einladung(models.Model):
    """Einladung an viele Kunden per E-Mail (ADR 0280): Zu einer zusätzlichen Lieferung dürfen
    sie an einem Tag außer der Reihe kommen. Der Text ist fest; die Tafel trägt nur ein, was es
    gibt, wann und wo. Wer die Mail bekommt, steht je Empfänger in ``EinladungEmpfaenger``."""

    class Stand(models.TextChoices):
        ENTWURF = "entwurf", "Entwurf"
        LAEUFT = "laeuft", "wird verschickt"
        ANGEHALTEN = "angehalten", "angehalten"
        FERTIG = "fertig", "verschickt"
        VERWORFEN = "verworfen", "verworfen"

    produkt = models.CharField(
        "Was gibt es?", max_length=120,
        help_text="Zum Beispiel „Fleisch“ oder „Joghurt und Käse“. Steht so in der Mail.",
    )  # fmt: skip
    datum = models.DateField("Tag")
    uhrzeit = models.TimeField("Beginn")
    ausgabestelle = models.ForeignKey(
        Ausgabestelle, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
        verbose_name="Wo",
        help_text="Name und Anschrift stehen in der Mail. Leer: kein Ort in der Mail.",
    )  # fmt: skip
    ort = models.CharField(max_length=300, blank=True, editable=False)  # wie er in der Mail steht
    zusatz = models.TextField(
        "Eigener Satz dazu", blank=True, max_length=500,
        help_text="Steht nur im deutschen Teil der Mail.",
    )  # fmt: skip
    mit_ausweis = models.BooleanField(
        "Satz „Bitte bringen Sie Ihren Tafelausweis mit.“", default=True
    )
    je_stunde = models.PositiveIntegerField(
        "Höchstens … Mails je Stunde", default=100,
        validators=[MinValueValidator(12), MaxValueValidator(2000)],
        help_text="Viele Mail-Anbieter begrenzen, wie viele Mails ein Postfach je Stunde "
                  "verschicken darf.",
    )  # fmt: skip
    # Eigener Text statt der festen Sätze (ADR 0280, Nachtrag): deutsch, mit Platzhaltern; die
    # Übersetzungen dazu je Sprache. Leer = die festen Sätze in allen Sprachen.
    eigener_text = models.TextField(blank=True, editable=False)
    uebersetzungen = models.JSONField(default=dict, blank=True, editable=False)
    auswahl = models.CharField(max_length=300, blank=True, editable=False)  # wer, als Text
    stand = models.CharField(max_length=12, choices=Stand.choices, default=Stand.ENTWURF)
    hinweis = models.CharField(max_length=300, blank=True, editable=False)  # warum angehalten
    erstellt_von = models.CharField(max_length=100, blank=True, editable=False)
    erstellt_am = models.DateTimeField(auto_now_add=True)
    gesendet_ab = models.DateTimeField(null=True, blank=True, editable=False)
    # festgehalten, bevor die Empfänger nach der Frist gelöscht werden
    anzahl_gesendet = models.PositiveIntegerField(null=True, blank=True, editable=False)
    anzahl_fehler = models.PositiveIntegerField(null=True, blank=True, editable=False)

    class Meta:
        verbose_name = "Einladung an Kunden"
        verbose_name_plural = "Einladungen an Kunden"
        ordering = ["-erstellt_am"]

    def __str__(self):
        return f"{self.produkt} am {self.datum:%d.%m.%Y}"


auditlog.register(Einladung)


class EinladungFassung(models.Model):
    """Gespeicherter Text einer Einladung zum Wiederverwenden (ADR 0280, Nachtrag): deutsch mit
    Platzhaltern, dazu die Übersetzungen, soweit vorhanden. Enthält nie Angaben zu Kunden."""

    name = models.CharField("Name", max_length=80, unique=True)
    text = models.TextField("Text")
    uebersetzungen = models.JSONField(default=dict, blank=True)
    geaendert_von = models.CharField(max_length=100, blank=True)
    geaendert_am = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Fassung des Einladungstexts"
        verbose_name_plural = "Fassungen des Einladungstexts"
        ordering = ["name"]

    def __str__(self):
        return self.name


auditlog.register(EinladungFassung)


class EinladungEmpfaenger(models.Model):
    """Wer eine Einladung bekommt und was daraus wurde. Arbeitsdaten des Versands: Sie werden
    einige Wochen nach dem Tag der Ausgabe gelöscht (``einladung.fristen_anwenden()``)."""

    class Stand(models.TextChoices):
        OFFEN = "offen", "noch nicht gesendet"
        GESENDET = "gesendet", "gesendet"
        FEHLER = "fehler", "nicht gesendet"

    einladung = models.ForeignKey(Einladung, on_delete=models.CASCADE, related_name="empfaenger")
    kundennummer = models.CharField(max_length=30)
    name = models.CharField(max_length=200, blank=True)
    email = models.EmailField()
    gruppe = models.CharField(max_length=12)  # Schlüssel aus einladung.GRUPPEN
    sprache = models.CharField(max_length=10, blank=True)  # zweite Sprache, leer = nur Deutsch
    an = models.BooleanField(default=True)  # im Entwurf angehakt
    stand = models.CharField(max_length=10, choices=Stand.choices, default=Stand.OFFEN)
    fehler = models.CharField(max_length=300, blank=True)
    gesendet_am = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Empfänger einer Einladung"
        verbose_name_plural = "Empfänger einer Einladung"
        ordering = ["name", "kundennummer"]
        indexes = [
            models.Index(fields=["einladung", "stand"]),
            models.Index(fields=["kundennummer"]),
        ]

    def __str__(self):
        return f"{self.kundennummer} ({self.get_stand_display()})"


class EinladungAbmeldung(models.Model):
    """Dieser Kunde möchte keine Einladungen per E-Mail (ADR 0280). Hängt an der Kundennummer und
    übersteht deshalb den Import des Kundenstamms, wie Notizen."""

    kundennummer = models.CharField(max_length=30, unique=True)
    eingetragen_von = models.CharField(max_length=100, blank=True)
    eingetragen_am = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Abmeldung von Einladungen"
        verbose_name_plural = "Abmeldungen von Einladungen"

    def __str__(self):
        return self.kundennummer


auditlog.register(EinladungAbmeldung)
