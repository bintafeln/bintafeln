"""Gebäude (ADR 0212): Geräte und Sensoren aus Home Assistant – anzeigen, schalten, warnen.

Home Assistant meldet sich selbst bei bintafeln (im Heimnetz wird nichts geöffnet): Es schickt die
Zustände der gewählten Geräte und holt dabei ab, was zu schalten ist.
"""

from auditlog.registry import auditlog
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

_NUR_ANZEIGE = "nur zur Anzeige, kann leer bleiben."


def _aufgabe(titel: str, hilfe: str):
    """Verweis auf das gemeldete Gerät, das eine Aufgabe der Türfreigabe hat (ADR 0214)."""
    return models.ForeignKey("Geraet", verbose_name=titel, help_text=hilfe, null=True, blank=True,
                             on_delete=models.SET_NULL, related_name="+")  # fmt: skip


class GebaeudeEinstellungen(models.Model):
    """Verbindung zu Home Assistant (Singleton). Der Schlüssel wird nur als Prüfwert gespeichert."""

    EINZIGE_ID = 1

    schluessel_hash = models.CharField(max_length=64, blank=True, editable=False)
    schluessel_vom = models.DateTimeField(null=True, blank=True, editable=False)
    letzter_kontakt = models.DateTimeField(null=True, blank=True, editable=False)
    # Türfreigabe per Anruf (ADR 0214): welche gemeldeten Geräte welche Aufgabe haben. bintafeln
    # kennt keine festen Kennungen; ohne die ersten fünf gibt es die Seite nicht.
    tuer_liste = _aufgabe(
        "Liste der gespeicherten Rufnummern",
        "Auswahl (select), deren Einträge „Nummer - Name“ lauten.",
    )
    tuer_nummer = _aufgabe("Feld für die neue Rufnummer", "Textfeld (text).")
    tuer_name = _aufgabe("Feld für den Namen zur Rufnummer", "Textfeld (text).")
    tuer_speichern = _aufgabe("Taste „Nummer speichern“", "Taste (button).")
    tuer_entfernen = _aufgabe("Taste „Nummer entfernen“", "Taste (button).")
    tuer_automatik = _aufgabe("Schalter „Automatik“", "Schalter (switch); " + _NUR_ANZEIGE)
    tuer_ziel = _aufgabe("Feld mit der Zielrufnummer", "Textfeld (text); " + _NUR_ANZEIGE)
    tuer_status = _aufgabe("Status der Türfreigabe", "Sensor (sensor); " + _NUR_ANZEIGE)
    # Öffnungen per Anruf in „Letzte Öffnungen“ (ADR 0257): wer zuletzt angerufen hat
    tuer_anrufer = _aufgabe(
        "Zuletzt anrufende Nummer",
        "Sensor (sensor), den Home Assistant beim Anruf auf die Rufnummer setzt; kann leer "
        "bleiben. Dann stehen Öffnungen per Anruf ohne Namen in „Letzte Öffnungen“.",
    )
    # Seite „Energie“ (ADR 0232): welcher gemeldete Sensor welcher Zähler ist. Ohne Gesamt-Energie
    # oder Gesamt-Leistung gibt es die Seite nicht.
    energie_gesamt = _aufgabe("Energie gesamt (Zählerstand)", "Sensor in kWh oder Wh.")
    leistung_gesamt = _aufgabe("Leistung gesamt (jetzt)", "Sensor in W oder kW.")
    energie_l1 = _aufgabe("Energie Phase L1", "Sensor in kWh oder Wh; kann leer bleiben.")
    energie_l2 = _aufgabe("Energie Phase L2", "Sensor in kWh oder Wh; kann leer bleiben.")
    energie_l3 = _aufgabe("Energie Phase L3", "Sensor in kWh oder Wh; kann leer bleiben.")
    leistung_l1 = _aufgabe("Leistung Phase L1", "Sensor in W oder kW; kann leer bleiben.")
    leistung_l2 = _aufgabe("Leistung Phase L2", "Sensor in W oder kW; kann leer bleiben.")
    leistung_l3 = _aufgabe("Leistung Phase L3", "Sensor in W oder kW; kann leer bleiben.")
    # Batteriewarnung (ADR 0219)
    # Heizungsseite (ADR 0229): feste Temperaturen zum Antippen, z. B. „Nacht 16; Normal 20“
    heizung_vorgaben = models.CharField(
        "Vorgaben für die Heizkörper", max_length=200, default="Nacht 16; Normal 20; Warm 22",
        help_text="Je Vorgabe ein Name und eine Temperatur, getrennt mit Semikolon, z. B. "
        "„Nacht 16; Normal 20; Warm 22“. Erlaubt sind 5 bis 30 °C in halben Graden.",
    )  # fmt: skip
    warnen_unter = models.PositiveSmallIntegerField(
        "Warnen unter … %", default=20, validators=[MaxValueValidator(100)],
        help_text="Liegt eine Batterie darunter, kommt die Eule. Home Assistant meldet meist nur "
        "10er-Schritte – bei 20 kommt sie also ab 10 %. 0 schaltet die Warnung aus.",
    )  # fmt: skip
    erinnern_nach = models.PositiveSmallIntegerField(
        "Erneut erinnern nach … Tagen", default=3,
        validators=[MinValueValidator(1), MaxValueValidator(60)],
        help_text="So lange ist nach „Gelesen“ Ruhe, solange die Batterie noch zu schwach ist.",
    )  # fmt: skip

    # Räume heizen (ADR 0252): Außenfühler und Vorlauf je Außentemperatur
    aussen_fuehler = models.ForeignKey(
        "Geraet", verbose_name="Außenfühler", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="+",
        help_text="Nicht nötig: sonst gilt das Wetter oben rechts (Modul „Wetter“). Ein Sensor aus "
        "Home Assistant mit °C geht vor, solange er frische Werte meldet.",
    )  # fmt: skip
    vorlauf_kalt = models.PositiveSmallIntegerField(
        "Vorlauf bei Kälte (Minuten)", default=60,
        validators=[MinValueValidator(0), MaxValueValidator(240)],
        help_text="So viele Minuten vor der Ankunft beginnt das Heizen, wenn es draußen kälter "
        "ist als die erste Grenze.",
    )  # fmt: skip
    grenze_mild = models.SmallIntegerField(
        "Erste Grenze (°C)", default=5,
        validators=[MinValueValidator(-30), MaxValueValidator(30)],
    )  # fmt: skip
    vorlauf_mild = models.PositiveSmallIntegerField(
        "Vorlauf ab der ersten Grenze (Minuten)", default=45,
        validators=[MinValueValidator(0), MaxValueValidator(240)],
    )  # fmt: skip
    grenze_warm = models.SmallIntegerField(
        "Zweite Grenze (°C)", default=10,
        validators=[MinValueValidator(-30), MaxValueValidator(30)],
    )  # fmt: skip
    vorlauf_warm = models.PositiveSmallIntegerField(
        "Vorlauf ab der zweiten Grenze (Minuten)", default=30,
        validators=[MinValueValidator(0), MaxValueValidator(240)],
    )  # fmt: skip
    # „Jetzt vorheizen“ (ADR 0252, Nachtrag): ein Knopf je Raum, immer auf diese Temperatur
    komfort_grad = models.DecimalField(
        "Komforttemperatur (°C)", max_digits=3, decimal_places=1, default=21,
        validators=[MinValueValidator(5), MaxValueValidator(30)],
        help_text="Auf diese Temperatur stellt der Knopf „Jetzt heizen“ die Heizkörper des Raums.",
    )  # fmt: skip
    absenk_grad = models.DecimalField(
        "Absenktemperatur (°C)", max_digits=3, decimal_places=1, default=16,
        validators=[MinValueValidator(5), MaxValueValidator(30)],
        help_text="Auf diese Temperatur stellt der Knopf „Alle Räume absenken“ die Heizkörper.",
    )  # fmt: skip
    vorheizen_raeume = models.TextField(
        "Räume zum Vorheizen", blank=True,
        help_text="Diese Räume bekommen einen Knopf auf der Seite „Räume heizen“. Ohne "
        "Häkchen stehen dort alle Räume mit freigegebenen Heizkörpern.",
    )  # fmt: skip

    class Meta:
        verbose_name = "Einstellungen Gebäude"
        verbose_name_plural = "Einstellungen Gebäude"

    def __str__(self):
        return "Einstellungen Gebäude"

    # Aufgabe → Bereich der Kennung, aus dem das Gerät stammen muss
    TUER_FELDER = {
        "tuer_liste": "select", "tuer_nummer": "text", "tuer_name": "text",
        "tuer_speichern": "button", "tuer_entfernen": "button", "tuer_automatik": "switch",
        "tuer_ziel": "text", "tuer_status": "sensor", "tuer_anrufer": "sensor",
    }  # fmt: skip
    # Seite „Energie“ (ADR 0232): Feld → Kurzname im Verlauf (gesamt, l1, l2, l3)
    ENERGIE_FELDER = {"energie_gesamt": "gesamt", "energie_l1": "l1", "energie_l2": "l2",
                      "energie_l3": "l3"}  # fmt: skip
    LEISTUNG_FELDER = {"leistung_gesamt": "gesamt", "leistung_l1": "l1", "leistung_l2": "l2",
                       "leistung_l3": "l3"}  # fmt: skip
    TUER_NOETIG = ("tuer_liste", "tuer_nummer", "tuer_name", "tuer_speichern", "tuer_entfernen")

    @classmethod
    def laden(cls):
        return cls.objects.get_or_create(pk=cls.EINZIGE_ID)[0]


class Abschnitt(models.Model):
    """Überschrift oder Gruppe auf einer Seite des Moduls (ADR 0220): die Tafel ordnet die Kacheln
    selbst an. Solange eine Seite keine Abschnitte hat, gliedert sie sich nach den Räumen."""

    class Seite(models.TextChoices):
        BATTERIEN = "batterien", "Batterien"
        FENSTER = "fenster", "Fenster und Türen"
        HEIZUNG = "heizung", "Heizung"
        SCHALTER = "schalter", "Kundenmonitore"
        SCHRANKE = "schranke", "Schranke"

    class Art(models.TextChoices):
        UEBERSCHRIFT = "ueberschrift", "Überschrift"
        GRUPPE = "gruppe", "Gruppe"
        FREI = "frei", "Freier Platz"

    class Breite(models.TextChoices):
        SCHMAL = "schmal", "schmal (ein Drittel)"
        HALB = "halb", "halbe Zeile"
        VOLL = "voll", "ganze Zeile"

    seite = models.CharField(max_length=20, choices=Seite.choices)
    art = models.CharField(max_length=15, choices=Art.choices, default=Art.GRUPPE)
    titel = models.CharField("Titel", max_length=80, blank=True)
    breite = models.CharField("Breite", max_length=10, choices=Breite.choices,
                              default=Breite.VOLL)  # fmt: skip
    reihenfolge = models.PositiveSmallIntegerField(default=0)

    class Meta:
        verbose_name = "Abschnitt einer Gebäude-Seite"
        verbose_name_plural = "Abschnitte der Gebäude-Seiten"
        ordering = ["seite", "reihenfolge", "pk"]

    def __str__(self):
        return self.titel or self.get_art_display()


class Geraet(models.Model):
    """Ein Gerät oder Sensor aus Home Assistant. Angelegt wird es beim ersten Melden; ob es auf
    der Seite steht und sich schalten lässt, entscheidet die Tafel."""

    class Art(models.TextChoices):
        HEIZUNG = "heizung", "Heizung"
        FENSTER = "fenster", "Fenster oder Tür"
        LICHT = "licht", "Licht oder Schalter"
        STROM = "strom", "Stromverbrauch"
        BATTERIE = "batterie", "Batterie"
        TASTE = "taste", "Taste (z. B. Schranke)"
        SONSTIGES = "sonstiges", "Sonstiger Wert"

    kennung = models.CharField("Kennung in Home Assistant", max_length=255, unique=True,
                               editable=False)  # fmt: skip
    name = models.CharField("Name", max_length=100)
    art = models.CharField("Art", max_length=10, choices=Art.choices, default=Art.SONSTIGES)
    raum = models.CharField("Raum oder Ort", max_length=80, blank=True,
                            help_text="Z. B. „Lager“ oder „Büro“; ordnet die Seite.")  # fmt: skip
    anzeigen = models.BooleanField("Auf der Seite zeigen", default=False)
    schaltbar = models.BooleanField(
        "Von bintafeln aus schaltbar", default=False,
        help_text="Nur Heizungen (wärmer, kälter, an, aus), Licht oder Schalter (an, aus) und "
        "Tasten (drücken).",
    )  # fmt: skip
    reihenfolge = models.PositiveSmallIntegerField("Reihenfolge", default=0)

    class Schalterseite(models.TextChoices):
        HEIZUNG = "heizung", "Heizung"
        SCHALTER = "schalter", "Kundenmonitore"
        SCHRANKE = "schranke", "Schranke"

    schalterseite = models.CharField(
        "Auch auf Seite", max_length=10, blank=True, choices=Schalterseite.choices,
        help_text="Nur für Schalter und Tasten: zusätzlich auf dieser Seite, z. B. eine "
        "Komfortschaltung auf „Heizung“ oder den Schrankenöffner auf „Schranke“. Heizungen "
        "stehen auf „Heizung“ ohnehin.",
    )  # fmt: skip
    # Monitor, der neben dem Schalter als kleine Vorschau erscheint (ADR 0230): Kennung eines
    # ``Bildschirm`` aus einem Modul, z. B. "aufruf:3"
    bildschirm = models.CharField(
        "Vorschau", max_length=40, blank=True,
        help_text="Nur auf „Kundenmonitore“: Welcher Monitor neben dem Schalter als kleines "
        "Bild erscheint.",
    )  # fmt: skip
    # Gruppe auf der Seite (ADR 0220); ohne steht das Gerät unter „Weitere“
    abschnitt = models.ForeignKey(Abschnitt, null=True, blank=True, on_delete=models.SET_NULL,
                                  related_name="geraete", editable=False)  # fmt: skip
    # Was Home Assistant zuletzt gemeldet hat – ändert sich laufend, deshalb nicht im Protokoll
    zustand = models.CharField(max_length=100, blank=True, editable=False)
    werte = models.JSONField(default=dict, blank=True, editable=False)  # ist, soll, einheit
    gemeldet_am = models.DateTimeField(null=True, blank=True, editable=False)
    # Wann sich der gemeldete Zustand zuletzt geändert hat (z. B. Fenster auf oder zu)
    geaendert_am = models.DateTimeField(null=True, blank=True, editable=False)
    # Batteriewarnung (ADR 0219): seit wann die Batterie unter der Grenze liegt; bleibt stehen,
    # wenn sie danach keinen Wert mehr meldet, und fällt erst weg, wenn sie wieder darüber liegt
    batterie_tief_seit = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        verbose_name = "Gerät"
        verbose_name_plural = "Geräte"
        ordering = ["raum", "reihenfolge", "name"]

    def __str__(self):
        return self.name

    @property
    def offen(self) -> bool:
        """Fenster oder Tür steht offen (Home Assistant meldet „on“ oder „open“)."""
        return self.art == self.Art.FENSTER and self.zustand in ("on", "open", "opening")

    @property
    def an(self) -> bool:
        return self.zustand not in ("off", "unavailable", "unknown", "", "closed")

    @property
    def unbekannt(self) -> bool:
        return self.zustand in ("unavailable", "unknown", "")


class Auftrag(models.Model):
    """Etwas, das Home Assistant schalten soll. Wartet, bis Home Assistant sich das nächste Mal
    meldet; wer es ausgelöst hat, steht dabei."""

    geraet = models.ForeignKey(Geraet, on_delete=models.CASCADE, related_name="auftraege")
    dienst = models.CharField(max_length=60)  # z. B. climate.set_temperature
    daten = models.JSONField(default=dict, blank=True)
    text = models.CharField(max_length=120)  # für Menschen: „Heizung Büro auf 21,5 °C“
    von = models.CharField(max_length=150)
    angelegt_am = models.DateTimeField(auto_now_add=True)
    abgeholt_am = models.DateTimeField(null=True, blank=True)
    # Auftrag der Türfreigabe (ADR 0214): geht auch an Geräte, die nicht „schaltbar“ sind, und
    # steht nicht in der Liste „Was geschaltet wurde“ auf der Übersicht
    tuer = models.BooleanField(default=False, editable=False)
    # Kein Auftrag, sondern eine Öffnung der Schranke außerhalb von bintafeln (ADR 0257), z. B.
    # per Anruf: nur festgehalten für „Letzte Öffnungen“, Home Assistant holt ihn nie ab
    anruf = models.BooleanField(default=False, editable=False)

    class Meta:
        verbose_name = "Schaltauftrag"
        verbose_name_plural = "Schaltaufträge"
        ordering = ["-angelegt_am", "-pk"]

    def __str__(self):
        return self.text


class BatterieRuhe(models.Model):
    """Wer eine Batteriewarnung als gelesen bestätigt hat, hat bis „bis“ Ruhe – je Batterie und
    Art der Warnung (ADR 0219)."""

    class Art(models.TextChoices):
        TIEF = "tief", "unter der Grenze"
        STUMM = "stumm", "meldet keinen Wert mehr"

    geraet = models.ForeignKey(Geraet, on_delete=models.CASCADE, related_name="+")
    benutzer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                 related_name="+")  # fmt: skip
    art = models.CharField(max_length=10, choices=Art.choices)
    bis = models.DateTimeField()

    class Meta:
        verbose_name = "Ruhe nach einer Batteriewarnung"
        verbose_name_plural = "Ruhe nach Batteriewarnungen"
        constraints = [models.UniqueConstraint(fields=["geraet", "benutzer", "art"],
                                               name="batterieruhe_einmal")]  # fmt: skip

    def __str__(self):
        return f"{self.geraet} ({self.get_art_display()})"


class BatteriePush(models.Model):
    """Diese Warnung ist als Push-Nachricht an diese Person gegangen (ADR 0219). Fällt bei
    „Gelesen“ weg, damit nach der Ruhe wieder eine kommt."""

    geraet = models.ForeignKey(Geraet, on_delete=models.CASCADE, related_name="+")
    benutzer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                 related_name="+")  # fmt: skip
    art = models.CharField(max_length=10, choices=BatterieRuhe.Art.choices)
    am = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Push-Nachricht zu einer Batteriewarnung"
        verbose_name_plural = "Push-Nachrichten zu Batteriewarnungen"
        constraints = [models.UniqueConstraint(fields=["geraet", "benutzer", "art"],
                                               name="batteriepush_einmal")]  # fmt: skip

    def __str__(self):
        return f"{self.geraet} ({self.get_art_display()})"


class Leistungswert(models.Model):
    """Leistung in Watt, wie Home Assistant sie gemeldet hat – für den Verlauf der letzten Tage
    auf der Seite „Energie“ (ADR 0232). Vorübergehend: nach ``LEISTUNG_TAGE`` gelöscht."""

    zeit = models.DateTimeField(db_index=True)
    gesamt = models.FloatField(null=True)
    l1 = models.FloatField(null=True)
    l2 = models.FloatField(null=True)
    l3 = models.FloatField(null=True)

    class Meta:
        verbose_name = "Leistung (Verlauf)"
        verbose_name_plural = "Leistung (Verlauf)"
        ordering = ["zeit"]

    def __str__(self):
        return f"{self.zeit:%d.%m.%Y %H:%M}: {self.gesamt} W"


class Temperaturwert(models.Model):
    """Temperatur im Raum und gewünschte Temperatur einer Heizung, wie Home Assistant sie gemeldet
    hat – für den Verlauf beim Klick auf den Namen der Heizung. Vorübergehend: nach
    ``temperatur.TAGE`` gelöscht."""

    geraet = models.ForeignKey(Geraet, on_delete=models.CASCADE, related_name="+")
    zeit = models.DateTimeField(db_index=True)
    ist = models.FloatField(null=True)
    soll = models.FloatField(null=True)

    class Meta:
        verbose_name = "Temperatur (Verlauf)"
        verbose_name_plural = "Temperaturen (Verlauf)"
        ordering = ["zeit"]

    def __str__(self):
        return f"{self.geraet} {self.zeit:%d.%m.%Y %H:%M}: {self.ist} °C"


class Energietag(models.Model):
    """Verbrauch eines Tages in kWh, gesamt und je Phase (ADR 0232). Aufaddiert aus den
    Zählerständen; ``stand_*`` ist der zuletzt gemeldete Zählerstand. Springt ein Zähler zurück
    (getauscht, neu gestartet), zählt dieser Sprung nicht als Verbrauch."""

    datum = models.DateField(unique=True)
    gesamt = models.FloatField(default=0)
    l1 = models.FloatField(default=0)
    l2 = models.FloatField(default=0)
    l3 = models.FloatField(default=0)
    stand_gesamt = models.FloatField(null=True)
    stand_l1 = models.FloatField(null=True)
    stand_l2 = models.FloatField(null=True)
    stand_l3 = models.FloatField(null=True)

    class Meta:
        verbose_name = "Stromverbrauch eines Tages"
        verbose_name_plural = "Stromverbrauch je Tag"
        ordering = ["datum"]

    def __str__(self):
        return f"{self.datum:%d.%m.%Y}: {self.gesamt:.1f} kWh"


class Vorheizen(models.Model):
    """Ein Raum soll zu einer Uhrzeit warm sein (ADR 0252): einmal an einem Tag oder jede Woche an
    gewählten Tagen. Wann es losgeht, hängt von der Außentemperatur ab (``vorheizen.py``)."""

    WOCHENTAGE = [("0", "Mo"), ("1", "Di"), ("2", "Mi"), ("3", "Do"), ("4", "Fr"), ("5", "Sa"),
                  ("6", "So")]  # fmt: skip

    titel = models.CharField("Anlass", max_length=80, blank=True,
                             help_text="Kann leer bleiben, z. B. „Dienstbesprechung“.")  # fmt: skip
    ankunft = models.TimeField("Warm um")
    datum = models.DateField("Am", null=True, blank=True)
    wochentage = models.CharField("Jede Woche am", max_length=20, blank=True)  # „0,2“ = Mo, Mi
    heizkoerper = models.ManyToManyField(Geraet, verbose_name="Heizkörper", blank=True,
                                         related_name="+")  # fmt: skip
    grad = models.DecimalField("Temperatur", max_digits=3, decimal_places=1, null=True, blank=True)
    schalter = models.ManyToManyField(Geraet, verbose_name="Komfortschaltung", blank=True,
                                      related_name="+")  # fmt: skip
    aktiv = models.BooleanField("Aktiv", default=True)
    angelegt_von = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                     on_delete=models.SET_NULL, related_name="+",
                                     editable=False)  # fmt: skip
    # Zuletzt ausgeführt: für welche Ankunft, wann und bei welcher Außentemperatur
    erledigt_fuer = models.DateTimeField(null=True, blank=True, editable=False)
    gestartet_am = models.DateTimeField(null=True, blank=True, editable=False)
    aussen = models.FloatField(null=True, blank=True, editable=False)
    meldung = models.CharField(max_length=300, blank=True, editable=False)

    class Meta:
        verbose_name = "Vorheizen"
        verbose_name_plural = "Vorheizen"
        ordering = ["datum", "ankunft", "pk"]

    def __str__(self):
        return self.titel or f"Vorheizen {self.ankunft:%H:%M}"

    @property
    def tage(self) -> list[int]:
        return sorted({int(t) for t in self.wochentage.split(",") if t.strip().isdigit()})

    @property
    def wiederkehrend(self) -> bool:
        return bool(self.tage)

    @property
    def tage_text(self) -> str:
        namen = dict(self.WOCHENTAGE)
        return ", ".join(namen[str(t)] for t in self.tage)


auditlog.register(
    Vorheizen,
    m2m_fields={"heizkoerper", "schalter"},
    exclude_fields=["erledigt_fuer", "gestartet_am", "aussen", "meldung"],
)
auditlog.register(GebaeudeEinstellungen, exclude_fields=["schluessel_hash", "letzter_kontakt"])
auditlog.register(
    Geraet, exclude_fields=["zustand", "werte", "gemeldet_am", "geaendert_am", "batterie_tief_seit"]
)
auditlog.register(Auftrag)
