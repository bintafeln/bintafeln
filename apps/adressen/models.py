"""Adressbuch (Modul 5, ADR 0044): Spender, Märkte, Partner, Presse, Behörden …

Grundlage für Spenden, Mitglieder und Serienbriefe. Kundendaten gehören nicht hierher; die
bleiben im Kundenstamm.
"""

import re

from auditlog.registry import auditlog
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models, transaction
from django.utils import timezone

from apps.core import zeichen

# Adressnummern beginnen hier (ADR 0133): Mitglieder haben ihre Mitgliedsnummer (1, 2, 3 …), alle
# anderen Adressen eine Nummer aus diesem eigenen Bereich – wie in Vereinsprogrammen üblich.
ADRESSNUMMER_AB = 2000


class AdressEinstellungen(models.Model):
    EINZIGE_ID = 1
    naechste_nummer = models.PositiveIntegerField(
        "Nächste Adressnummer", default=ADRESSNUMMER_AB,
        help_text="Für Spender und alle anderen Adressen ohne Mitgliedschaft. Mitglieder haben "
        "ihre Mitgliedsnummer. Wählen Sie die Zahl so, dass Mitgliedsnummern sie nie erreichen.",
    )  # fmt: skip

    abo_einzugstag = models.PositiveSmallIntegerField(
        "Tag der Abbuchung der Spenden-Abos",
        default=1,
        validators=[MinValueValidator(1), MaxValueValidator(28)],
        help_text="An welchem Tag des Monats die Spenden-Abos abgebucht werden (1 bis 28). Mit "
        "diesem Tag trägt das Einlesen einer Dauerspender-Liste erste und letzte Zahlung ein.",
    )

    class Meta:
        verbose_name = "Einstellungen für Adressnummern"
        verbose_name_plural = "Einstellungen für Adressnummern"

    def __str__(self):
        return "Einstellungen für Adressnummern"

    @classmethod
    def laden(cls):
        einstellungen, _ = cls.objects.get_or_create(pk=cls.EINZIGE_ID)
        return einstellungen


def naechste_adressnummer() -> int:
    """Nächste freie Adressnummer (Zeile gesperrt, damit nie doppelt). Übersprungen werden
    vergebene Adressnummern und gleich lautende Mitgliedsnummern, damit eine Nummer im Adressbuch
    immer nur eine Person meint (ADR 0133)."""
    from apps.mitglieder.models import Mitglied

    with transaction.atomic():
        e = AdressEinstellungen.laden()
        e = AdressEinstellungen.objects.select_for_update().get(pk=e.pk)
        nummer = e.naechste_nummer
        while (Adresse.objects.filter(nummer=nummer).exists()
               or Mitglied.objects.filter(nummer=str(nummer)).exists()):  # fmt: skip
            nummer += 1
        e.naechste_nummer = nummer + 1
        e.save(update_fields=["naechste_nummer"])
        return nummer


class AdressKategorie(models.Model):
    name = models.CharField("Name", max_length=100, unique=True)
    aktiv = models.BooleanField("Aktiv", default=True)
    reihenfolge = models.PositiveSmallIntegerField("Reihenfolge", default=0)

    class Meta:
        verbose_name = "Adresskategorie"
        verbose_name_plural = "Adresskategorien"
        ordering = ["reihenfolge", "name"]

    def __str__(self):
        return self.name


def emails_ordnen(text: str, haupt: str = "") -> list[str]:
    """Zerlegt „Weitere E-Mail-Adressen“ (Komma, Semikolon, Leerraum oder Zeilenwechsel) in eine
    geprüfte Liste ohne Doppelte und ohne die Haupt-E-Mail. Ungültiges: ``ValidationError``."""
    from django.core.validators import validate_email

    gesehen, liste = {(haupt or "").strip().lower()}, []
    for teil in (text or "").replace(";", ",").replace("\n", ",").replace(" ", ",").split(","):
        teil = teil.strip()
        if not teil or teil.lower() in gesehen:
            continue
        try:
            validate_email(teil)
        except ValidationError:
            raise ValidationError(f"„{teil}“ ist keine gültige E-Mail-Adresse.") from None
        gesehen.add(teil.lower())
        liste.append(teil)
    return liste


OHNE_KATEGORIE = "ohne"  # Wert im Filter „Kategorie“ für Adressen, die keine tragen


def nach_kategorie(queryset, werte, adresse="adresse"):
    """Filter „Kategorie“ (mehrere wählbar) für Listen, deren Zeilen an einer Adresse hängen
    (Team, Mitglieder, Spenden): nur Zeilen, deren Adresse eine der Kategorien trägt. ``adresse``
    ist der Weg von der Zeile zur Adresse („pk“ im Adressbuch selbst). Liefert die gefilterte
    Abfrage und die geprüften Werte (leer = alle). Der Wert ``OHNE_KATEGORIE`` steht für Adressen
    ohne jede Kategorie."""
    werte = [w for w in werte if str(w).isdigit() or w == OHNE_KATEGORIE]
    if werte:
        # über eine Unterabfrage: keine doppelten Zeilen, wenn eine Adresse mehrere davon trägt
        wahl = models.Q(kategorien__pk__in=[w for w in werte if w != OHNE_KATEGORIE])
        if OHNE_KATEGORIE in werte:  # Adressen ganz ohne Kategorie
            wahl |= models.Q(kategorien__isnull=True)
        mit = Adresse.objects.filter(wahl).values("pk")
        queryset = queryset.filter(**{f"{adresse}__in": mit})
    return queryset, werte


SPENDER = "Spender"  # Kategorie aus Migration 0002, wird bei Spenden automatisch gesetzt


def als_spender_markieren(adressen) -> None:
    """Gibt den Adressen die Kategorie „Spender“ (ADR 0132). Nur hinzufügen, nie entfernen: Wer
    Mitglied oder Helfer ist, bleibt es. Hat die Tafel die Kategorie abgeschaltet, passiert nichts;
    fehlt sie, wird sie angelegt."""
    kategorie, _ = AdressKategorie.objects.get_or_create(name=SPENDER)
    if kategorie.aktiv:
        kategorie.adressen.add(*adressen)


class Adresse(models.Model):
    class Art(models.TextChoices):
        ORGANISATION = "organisation", "Organisation (Markt, Firma, Verein, Behörde …)"
        PERSON = "person", "Person"

    art = models.CharField("Art", max_length=15, choices=Art.choices, default=Art.ORGANISATION)
    organisation = models.CharField("Organisation", max_length=200, blank=True)
    anrede = models.CharField("Anrede", max_length=30, blank=True)
    titel = models.CharField("Titel", max_length=50, blank=True, help_text="z. B. Dr.")
    vorname = models.CharField("Vorname", max_length=100, blank=True)
    nachname = models.CharField("Nachname", max_length=100, blank=True)
    # Zweite Person an derselben Adresse (Ehepaar, Gemeinschaftskonto): eine Adresse, eine
    # Zuwendungsbestätigung, beide Namen (ADR 0203)
    anrede2 = models.CharField("Anrede der zweiten Person", max_length=30, blank=True)
    vorname2 = models.CharField("Vorname der zweiten Person", max_length=100, blank=True)
    nachname2 = models.CharField(
        "Nachname der zweiten Person", max_length=100, blank=True,
        help_text="Leer = derselbe Nachname wie die erste Person.",
    )  # fmt: skip
    zweite_zuerst = models.BooleanField(
        "Zweite Person zuerst nennen", default=False,
        help_text="In Anschrift, Briefanrede und Zuwendungsbestätigung steht dann die zweite "
        "Person vor der ersten.",
    )  # fmt: skip
    geburtsdatum = models.DateField(
        "Geburtsdatum", null=True, blank=True,
        help_text="Nur bei Personen, z. B. für Geburtstagslisten.",
    )  # fmt: skip
    ansprechperson = models.CharField(
        "Ansprechperson", max_length=200, blank=True,
        help_text="Bei Organisationen, z. B. „Frau Muster, Filialleitung“.",
    )  # fmt: skip
    strasse = models.CharField("Straße und Hausnummer", max_length=200, blank=True)
    zusatz = models.CharField(
        "Zweite Adresszeile", max_length=200, blank=True,
        help_text="z. B. „c/o …“, Postfach oder Abteilung; steht im Brief über der Straße.",
    )  # fmt: skip
    plz = models.CharField("PLZ", max_length=10, blank=True)
    ort = models.CharField("Ort", max_length=100, blank=True)
    land = models.CharField("Land", max_length=100, blank=True, help_text="Leer = Deutschland")
    telefon = models.CharField("Telefon", max_length=50, blank=True)
    mobil = models.CharField("Mobil", max_length=50, blank=True)
    email = models.EmailField("E-Mail", blank=True)
    # Die Haupt-E-Mail oben gilt für Konto, Einladungen und Serienbriefe; hier steht, unter
    # welchen Adressen die Person sonst noch erreichbar ist.
    email_weitere = models.CharField(
        "Weitere E-Mail-Adressen", max_length=500, blank=True,
        help_text="Mehrere mit Komma trennen. Post aus bintafeln (Einladung, Serienbrief) geht "
        "an die E-Mail darüber.",
    )  # fmt: skip
    webseite = models.URLField("Webseite", blank=True)
    nummer = models.PositiveIntegerField(
        "Adressnummer", null=True, blank=True, unique=True,
        help_text="Wird automatisch vergeben, außer bei Mitgliedern (die haben ihre "
        "Mitgliedsnummer).",
    )  # fmt: skip
    kategorien = models.ManyToManyField(
        AdressKategorie, blank=True, related_name="adressen", verbose_name="Kategorien"
    )
    notiz = models.TextField("Notiz", blank=True)
    # Für Personen, die mitarbeiten, das Login-Konto. Ob und wie jemand im Dienstplan/Fahrdienst
    # einteilbar ist, ergibt sich aus der Rolle des Kontos (ADR 0097), nicht mehr aus eigenen
    # Feldern. Die Verknüpfung zum Konto ist fest 1:1; das Konto bleibt das Anmelde-Objekt.
    konto = models.OneToOneField(
        "konten.Benutzer", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="adresse", verbose_name="Konto",
        help_text="Das Anmelde-Konto dieser Person (für Helfer, die sich selbst anmelden).",
    )  # fmt: skip
    einwilligung_post = models.DateField(
        "Einwilligung Post seit", null=True, blank=True,
        help_text="Datum, ab dem Briefe (z. B. Serienbriefe) erlaubt sind.",
    )  # fmt: skip
    einwilligung_email = models.DateField("Einwilligung E-Mail seit", null=True, blank=True)
    veroeffentlichen = models.DateField(
        "Name darf veröffentlicht werden seit", null=True, blank=True,
        help_text="Z. B. als Spender auf der Webseite oder im Jahresbericht.",
    )  # fmt: skip
    nicht_zustellbar_seit = models.DateField(
        "Post nicht zustellbar seit", null=True, blank=True,
        help_text="Ein Brief kam zurück. Leeren, sobald die Anschrift wieder stimmt.",
    )  # fmt: skip
    angelegt_am = models.DateTimeField("Angelegt am", auto_now_add=True)
    geaendert_am = models.DateTimeField("Geändert am", null=True, blank=True)
    geaendert_von = models.CharField("Geändert von", max_length=150, blank=True)

    class Meta:
        verbose_name = "Adresse"
        verbose_name_plural = "Adressen"
        ordering = ["organisation", "nachname", "vorname", "pk"]

    def __str__(self):
        return self.name

    # Text aus anderen Programmen (Import, ausgelesene PDFs): Ligaturen und unsichtbare Zeichen
    # erscheinen im Druck als schwarzer Block
    TEXTFELDER = ("organisation", "titel", "vorname", "nachname", "vorname2", "nachname2",
                  "ansprechperson", "strasse", "zusatz", "plz", "ort", "land")  # fmt: skip

    def save(self, *args, **kwargs):
        for feld in self.TEXTFELDER:
            setattr(self, feld, zeichen.bereinigen(getattr(self, feld)))
        # Adressnummer für alle ohne Mitgliedschaft (ADR 0133). Wer gerade als Mitglied angelegt
        # wird, setzt ``als_mitglied`` – er bekommt seine Mitgliedsnummer statt einer Adressnummer.
        if (
            self.nummer is None
            and not getattr(self, "als_mitglied", False)
            and not self.mitgliedsnummer
        ):
            self.nummer = naechste_adressnummer()
        self._email_des_kontos_behalten()
        super().save(*args, **kwargs)
        self._email_ans_konto()

    # An die E-Mail eines Kontos gehen Einladung und Passwort-Link. Über die Adresse ändert sie
    # deshalb nur, wer das Konto verwalten darf: Die Ansicht setzt dann ``email_darf_ans_konto``.
    # Ohne das (Sammeländerung, Import, Abgleich) bleibt die E-Mail des Kontos stehen.
    email_darf_ans_konto = False

    def email_gehoert_konto(self) -> bool:
        """Hängt an dieser Adresse ein persönliches Konto mit eigener E-Mail?"""
        return bool(self.konto_id and self.konto.stelle_id is None and self.konto.email)

    def _email_des_kontos_behalten(self) -> None:
        if self.email and not self.email_darf_ans_konto and self.email_gehoert_konto():
            self.email = self.konto.email

    def _email_ans_konto(self) -> None:
        """Adresse und Konto gehören zusammen: Die E-Mail der Adresse gilt auch fürs Konto (dorthin
        gehen Einladung und Passwort-Link, sie steht in den Team-Listen). Eine leere E-Mail löscht
        die des Kontos nicht."""
        if not self.konto_id or not self.email or not self.email_darf_ans_konto:
            return
        konto = self.konto
        if konto.stelle_id is None and konto.email != self.email:
            konto.email = self.email
            konto.save(update_fields=["email"])

    @property
    def mitgliedsnummer(self) -> str:
        if self.pk is None:
            return ""
        try:
            return self.mitglied.nummer
        except models.ObjectDoesNotExist:
            return ""

    @property
    def nummer_anzeige(self) -> str:
        """Die Nummer im Adressbuch: bei Mitgliedern die Mitgliedsnummer, sonst die Adressnummer."""
        return self.mitgliedsnummer or (str(self.nummer) if self.nummer else "")

    def clean(self):
        if self.art == self.Art.PERSON and not self.nachname:
            raise ValidationError({"nachname": "Bei einer Person ist der Nachname nötig."})
        if self.art == self.Art.ORGANISATION and not self.organisation:
            raise ValidationError({"organisation": "Bitte den Namen der Organisation angeben."})
        if self.art == self.Art.ORGANISATION and self.konto_id:
            raise ValidationError("Ein Konto gibt es nur bei einer Person, nicht bei einer "
                                  "Organisation.")  # fmt: skip
        try:
            weitere = emails_ordnen(self.email_weitere, self.email)
        except ValidationError as fehler:
            raise ValidationError({"email_weitere": fehler.messages}) from None
        if weitere and not self.email:
            self.email = weitere.pop(0)  # ohne Haupt-E-Mail rückt die erste nach
        self.email_weitere = ", ".join(weitere)
        if len(self.email_weitere) > 500:
            raise ValidationError({"email_weitere": "Das sind zu viele Adressen für dieses Feld."})

    @property
    def emails(self) -> list[str]:
        """Alle E-Mail-Adressen der Person, die Haupt-E-Mail zuerst."""
        weitere = [t.strip() for t in self.email_weitere.split(",") if t.strip()]
        return ([self.email] if self.email else []) + weitere

    @property
    def hat_zweite(self) -> bool:
        return bool(self.art == self.Art.PERSON and self.vorname2.strip())

    @property
    def personen(self) -> list[tuple[str, str, str, str]]:
        """Die Personen der Adresse in der Reihenfolge, in der sie genannt werden: je (Anrede,
        Titel, Vorname, Nachname). Die zweite Person trägt den Nachnamen der ersten, wenn kein
        eigener eingetragen ist."""
        erste = (self.anrede, self.titel, self.vorname, self.nachname)
        if not self.hat_zweite:
            return [erste]
        zweite = (self.anrede2, "", self.vorname2, self.nachname2 or self.nachname)
        return [zweite, erste] if self.zweite_zuerst else [erste, zweite]

    def _zusammen(self, mit_anrede: bool) -> str:
        """„Erika und Max Mustermann“ bei gleichem Nachnamen, sonst beide Namen ganz."""
        personen = self.personen

        def teil(p, mit_nachname=True):
            anrede = p[0] if mit_anrede and p[0] in ("Frau", "Herr") else ""
            stuecke = (anrede, p[1] if mit_anrede else "", p[2], p[3] if mit_nachname else "")
            return " ".join(t for t in stuecke if t)

        if len(personen) == 1:
            return teil(personen[0])
        gleich = personen[0][3] == personen[1][3]
        text = f"{teil(personen[0], not gleich)} und {teil(personen[1])}"
        if mit_anrede and self.anrede in ("Eheleute", "Familie"):
            text = f"{self.anrede} {text}"
        return text

    @property
    def personenname(self) -> str:
        if self.hat_zweite:
            return self._zusammen(mit_anrede=False)
        return " ".join(t for t in (self.vorname, self.nachname) if t)

    @property
    def mail(self) -> str:
        """E-Mail für Benachrichtigungen: die des Kontos, sonst die der Adresse."""
        return (self.konto.email if self.konto_id else "") or self.email

    @property
    def name(self) -> str:
        if self.art == self.Art.ORGANISATION:
            return self.organisation or self.personenname
        return self.personenname or self.organisation

    @property
    def anschrift_vollstaendig(self) -> bool:
        """Ob Name, Straße, PLZ und Ort da sind (im Ausland genügt das Land statt der PLZ) – ohne
        das gibt es keine Zuwendungsbestätigung und keinen Dankesbrief (``vollstaendig_q()``)."""
        return bool(self.name.strip() and self.strasse.strip() and self.ort.strip()
                    and (self.plz.strip() or self.land.strip()))  # fmt: skip

    @property
    def anschrift_zeilen(self) -> list[str]:
        """Anschrift für Briefe und Fensterumschläge."""
        zeilen = []
        if self.art == self.Art.ORGANISATION:
            zeilen.append(self.organisation)
            if self.ansprechperson:
                zeilen.append(self.ansprechperson)
        else:
            if self.hat_zweite:
                zeilen.append(self._zusammen(mit_anrede=True))
            else:
                teile = (self.anrede, self.titel, self.vorname, self.nachname)
                zeilen.append(" ".join(t for t in teile if t))
        zeilen += [
            self.zusatz,
            self.strasse,
            " ".join(t for t in (self.plz, self.ort) if t),
            self.land,
        ]
        return [z for z in zeilen if z]


def vollstaendig_q(vor: str = "") -> models.Q:
    """Adressen mit vollständiger Anschrift (wie ``Adresse.anschrift_vollstaendig``); ``vor``
    z. B. ``"adresse__"``, wenn von einer Spende aus gefiltert wird."""
    from django.db.models import Q

    def leer(feld):
        return Q(**{f"{vor}{feld}": ""})

    name = ~leer("nachname") | ~leer("organisation") | ~leer("vorname")
    return name & ~leer("strasse") & ~leer("ort") & (~leer("plz") | ~leer("land"))


def iban_normal(text: str) -> str:
    """IBAN ohne Leerzeichen und in Großbuchstaben – so wird sie gespeichert und verglichen."""
    return "".join(str(text or "").split()).upper()


# Zeichen, die eine SEPA-Mandatsreferenz enthalten darf
MANDATSREFERENZ = re.compile(r"[A-Za-z0-9+?/\-:().,' ]{1,35}")


def iban_gueltig(iban: str) -> bool:
    """Prüfziffer nach ISO 13616 (Modulo 97)."""
    iban = iban_normal(iban)
    if not (15 <= len(iban) <= 34 and iban[:2].isalpha() and iban[2:4].isdigit()
            and iban.isalnum() and iban.isascii()):  # fmt: skip
        return False
    return int("".join(str(int(z, 36)) for z in iban[4:] + iban[:4])) % 97 == 1


# Spenden-Abo: Abstand in Monaten und – solange kein Tag eingetragen ist – die Monate, in denen
# zum Ersten eingezogen wird
ABO_ABSTAND = {"monat": 1, "quartal": 3, "halbjahr": 6, "jahr": 12}
ABO_MONATE = {"monat": range(1, 13), "quartal": (1, 4, 7, 10), "halbjahr": (1, 7), "jahr": (1,)}


def _monate_weiter(tag, monate: int):
    """Der Monatserste ``monate`` Monate nach dem Monat von ``tag``."""
    nummer = tag.year * 12 + tag.month - 1 + monate
    return tag.replace(year=nummer // 12, month=nummer % 12 + 1, day=1)


class Bankverbindung(models.Model):
    """Bankdaten, Lastschriftmandat und Spenden-Abo einer Adresse (ADR 0190). Eigenes Modell,
    weil nur wenige sie sehen dürfen (Recht ``adressen.bankdaten``) und die meisten Adressen
    keine haben."""

    adresse = models.OneToOneField(Adresse, on_delete=models.CASCADE, related_name="bank")
    iban = models.CharField("IBAN", max_length=34, blank=True, db_index=True)
    zahlungsart = models.CharField("Zahlungsart", max_length=15, blank=True)
    mandat_art = models.CharField("Art des Mandats", max_length=50, blank=True,
                                  help_text="z. B. Basismandat")  # fmt: skip
    mandat_erteilt_am = models.DateField("Mandat erteilt am", null=True, blank=True)
    mandat_gueltig_bis = models.DateField("Mandat gültig bis", null=True, blank=True)
    mandatsreferenz = models.CharField(
        "Mandatsreferenz", max_length=35, blank=True,
        help_text="Das Aktenzeichen des Lastschriftmandats; steht bei jeder Lastschrift auf dem "
        "Kontoauszug des Zahlers. Bei schon eingezogenen Mandaten die bisherige übernehmen.",
    )  # fmt: skip
    abo = models.CharField("Spenden-Abo", max_length=10, blank=True)
    abo_betrag = models.DecimalField(
        "Betrag des Spenden-Abos", max_digits=10, decimal_places=2, null=True, blank=True,
        help_text="Je Abbuchung, in Euro.",
    )  # fmt: skip
    abo_naechster_einzug = models.DateField(
        "Nächster Einzug am", null=True, blank=True,
        help_text="Wann das Spenden-Abo das nächste Mal eingezogen wird. Rückt nach jedem "
        "eingereichten Lastschriftlauf von selbst weiter. Leer = nach dem Rhythmus zum nächsten "
        "Monatsersten (je Quartal 1.1./1.4./1.7./1.10., je Halbjahr 1.1./1.7., jährlich 1.1.).",
    )  # fmt: skip
    abo_erste_zahlung = models.DateField(
        "Erste Zahlung am", null=True, blank=True,
        help_text="Wenn das Spenden-Abo erst später beginnt: der Tag der ersten Zahlung. In den "
        "Monaten davor wird es beim Aufteilen einer Sammellastschrift nicht angeboten. Leer = "
        "läuft schon.",
    )  # fmt: skip
    abo_letzte_zahlung = models.DateField(
        "Letzte Zahlung am", null=True, blank=True,
        help_text="Bei einer Kündigung: der Tag der letzten Zahlung (z. B. 30.09.). Danach wird "
        "das Spenden-Abo nicht mehr eingezogen. Leer = läuft weiter.",
    )  # fmt: skip
    abo_betrag_neu = models.DecimalField(
        "Neuer Betrag", max_digits=10, decimal_places=2, null=True, blank=True,
        help_text="Wenn sich der Betrag ändert: der neue Betrag je Abbuchung, in Euro.",
    )  # fmt: skip
    abo_betrag_ab = models.DateField(
        "Neuer Betrag gilt ab", null=True, blank=True,
        help_text="Ab diesem Tag wird der neue Betrag eingezogen (z. B. 01.01.); vorher der "
        "bisherige. Ist der Tag erreicht, wird der neue Betrag beim nächsten Speichern zum Betrag.",
    )  # fmt: skip
    geaendert_am = models.DateTimeField("Geändert am", auto_now=True)
    geaendert_von = models.CharField("Geändert von", max_length=150, blank=True)

    class Meta:
        verbose_name = "Bankverbindung und Spenden-Abo"
        verbose_name_plural = "Bankverbindungen und Spenden-Abos"
        constraints = [
            models.UniqueConstraint(
                fields=["mandatsreferenz"], condition=~models.Q(mandatsreferenz=""),
                name="mandatsreferenz_eindeutig",
            ),
        ]  # fmt: skip

    def __str__(self):
        return f"Bankverbindung von {self.adresse}"

    def save(self, *args, **kwargs):
        self.iban = iban_normal(self.iban)
        self.mandatsreferenz = " ".join(self.mandatsreferenz.split())
        super().save(*args, **kwargs)

    def clean(self):
        if self.iban and not iban_gueltig(self.iban):
            raise ValidationError({"iban": "Diese IBAN stimmt nicht (Prüfziffer). Bitte prüfen."})
        if self.mandatsreferenz and not MANDATSREFERENZ.fullmatch(self.mandatsreferenz.strip()):
            raise ValidationError({"mandatsreferenz": "Erlaubt sind Buchstaben ohne Umlaute, "
                                   "Ziffern und + ? / - : ( ) . , ' sowie Leerzeichen, höchstens "
                                   "35 Zeichen."})  # fmt: skip
        if self.abo and not self.abo_betrag:
            raise ValidationError({"abo_betrag": "Bitte den Betrag des Spenden-Abos angeben."})
        if not self.abo:
            self.abo_naechster_einzug = None  # ohne Abo kein Einzug
            self.abo_erste_zahlung = self.abo_letzte_zahlung = None
            self.abo_betrag_neu = self.abo_betrag_ab = None
        if (self.abo_erste_zahlung and self.abo_letzte_zahlung
                and self.abo_letzte_zahlung < self.abo_erste_zahlung):  # fmt: skip
            raise ValidationError({"abo_letzte_zahlung": "Liegt vor der ersten Zahlung."})
        if self.abo_betrag_neu is not None and self.abo_betrag_neu <= 0:
            raise ValidationError({"abo_betrag_neu": "Der neue Betrag muss größer als 0 sein."})
        if self.abo_betrag_neu and not self.abo_betrag_ab:
            raise ValidationError({"abo_betrag_ab": "Bitte angeben, ab wann der neue Betrag gilt."})
        if self.abo_betrag_ab and not self.abo_betrag_neu:
            raise ValidationError({"abo_betrag_neu": "Bitte den neuen Betrag angeben."})
        if (
            self.mandat_erteilt_am
            and self.mandat_gueltig_bis
            and (self.mandat_gueltig_bis < self.mandat_erteilt_am)
        ):
            raise ValidationError({"mandat_gueltig_bis": "Liegt vor dem Tag der Erteilung."})

    @property
    def leer(self) -> bool:
        return not any((self.iban, self.zahlungsart, self.mandat_art, self.mandat_erteilt_am,
                        self.mandat_gueltig_bis, self.abo, self.abo_betrag))  # fmt: skip

    @property
    def iban_lesbar(self) -> str:
        return " ".join(self.iban[i : i + 4] for i in range(0, len(self.iban), 4))

    def naechster_einzug(self, heute=None):
        """Wann das Spenden-Abo das nächste Mal eingezogen wird: der eingetragene Tag (auch wenn
        er schon vorbei ist – dann ist der Einzug überfällig), sonst der nächste Monatserste im
        Rhythmus des Abos. ``None`` ohne Abo und wenn der Tag nach der letzten Zahlung liegt
        (gekündigt)."""
        if not self.abo or not self.abo_betrag:
            return None
        if self.abo_naechster_einzug:
            tag = self.abo_naechster_einzug
        else:
            heute = heute or timezone.localdate()
            tag = heute if heute.day == 1 else _monate_weiter(heute, 1)
            monate = ABO_MONATE.get(self.abo)
            if not monate:
                return None
            while tag.month not in monate:
                tag = _monate_weiter(tag, 1)
        return None if self.abo_beendet(tag) else tag

    def abo_beendet(self, am) -> bool:
        """Ob das Spenden-Abo an diesem Tag nicht mehr eingezogen werden darf: gekündigt, und
        der Tag liegt nach der letzten Zahlung."""
        return bool(self.abo_letzte_zahlung and am > self.abo_letzte_zahlung)

    def abo_begonnen(self, monat) -> bool:
        """Ob das Spenden-Abo im Monat von ``monat`` schon läuft (erste Zahlung in diesem Monat
        oder früher)."""
        erste = self.abo_erste_zahlung
        return not erste or (erste.year, erste.month) <= (monat.year, monat.month)

    def abos_im_monat(self, monat, zeitraeume=None) -> list:
        """Was im Monat von ``monat`` abgebucht wurde oder wird: je Spenden-Abo ``(Rhythmus,
        Betrag)``, das häufigste zuerst – eine Adresse kann je Rhythmus eines haben (z. B.
        monatlich und jährlich). Für Monate, die eine eingelesene Dauerspender-Liste abdeckt,
        gilt deren Stand (``AboAbschnitt`` – auch „in diesem Zeitraum kein Abo“; wer in der Liste
        eines eingelesenen Zeitraums gar nicht vorkommt, hat dort keines). Sonst die Angaben am
        Abo: läuft zwischen erster und letzter Zahlung; nach der jüngsten Liste laufen daneben
        die weiteren Abos weiter, die an deren Ende noch liefen. ``zeitraeume``: die eingelesenen
        Zeiträume (``AboZeitraum.spannen()``), wenn der Aufrufer sie schon hat."""
        monat = monat.replace(day=1)
        abschnitte = list(self.abo_abschnitte.all()) if self.pk else []
        hier = [a for a in abschnitte if a.von <= monat <= a.bis]
        if hier:
            if any(not a.rhythmus for a in hier):  # ausdrücklich: gar kein Abo
                return []
            return _abos_geordnet({a.rhythmus: a.betrag for a in hier if a.betrag})
        if zeitraeume is None:
            zeitraeume = AboZeitraum.spannen()
        # eine Liste für diesen Zeitraum ist eingelesen, und diese Person steht nicht darin
        for von, bis in zeitraeume:
            if von <= monat <= bis and not any(a.von <= bis and a.bis >= von for a in abschnitte):
                return []
        gefunden = {}
        if (self.abo and self.abo_betrag and not self.abo_beendet(monat)
                and self.abo_begonnen(monat)):  # fmt: skip
            gefunden[self.abo] = self.abo_betrag_am(monat)
        juengste = max((bis for _, bis in zeitraeume), default=None)
        if juengste and monat > juengste:
            for a in abschnitte:
                if a.bis == juengste and a.betrag and a.rhythmus != self.abo:
                    gefunden.setdefault(a.rhythmus, a.betrag)
        return _abos_geordnet(gefunden)

    def abo_im_monat(self, monat, zeitraeume=None):
        """Das (häufigste) Spenden-Abo des Monats als ``(Rhythmus, Betrag)`` oder ``None`` –
        alle liefert ``abos_im_monat()``."""
        alle = self.abos_im_monat(monat, zeitraeume)
        return alle[0] if alle else None

    def abo_betrag_am(self, am):
        """Der Betrag des Spenden-Abos an diesem Tag: ab dem Stichtag der neue Betrag, vorher
        der bisherige (``None`` ohne Betrag)."""
        if self.abo_betrag_neu and self.abo_betrag_ab and am >= self.abo_betrag_ab:
            return self.abo_betrag_neu
        return self.abo_betrag

    @property
    def abo_betrag_heute(self):
        return self.abo_betrag_am(timezone.localdate())

    def betrag_umstellen(self, heute=None) -> bool:
        """Ist der Stichtag erreicht, wird der neue Betrag zum Betrag des Abos (ohne zu
        speichern). Liefert, ob sich etwas geändert hat."""
        heute = heute or timezone.localdate()
        if self.abo_betrag_neu and self.abo_betrag_ab and self.abo_betrag_ab <= heute:
            self.abo_betrag = self.abo_betrag_neu
            self.abo_betrag_neu = self.abo_betrag_ab = None
            return True
        return False

    def einzug_weiter(self, eingezogen_am) -> None:
        """Nach einem Einzug: der nächste ist einen Abstand später (zum Monatsersten)."""
        abstand = ABO_ABSTAND.get(self.abo)
        if abstand:
            self.abo_naechster_einzug = _monate_weiter(eingezogen_am, abstand)
            self.save(update_fields=["abo_naechster_einzug", "geaendert_am"])

    @property
    def abo_anzeige(self) -> str:
        from apps.core.auswahl import SPENDEN_ABOS

        return dict(SPENDEN_ABOS).get(self.abo, self.abo)

    @property
    def zahlungsart_anzeige(self) -> str:
        from apps.core.auswahl import SPENDER_ZAHLUNGSARTEN

        return dict(SPENDER_ZAHLUNGSARTEN).get(self.zahlungsart, self.zahlungsart)


ABO_FOLGE = ("monat", "quartal", "halbjahr", "jahr")


def _abos_geordnet(gefunden: dict) -> list:
    return sorted(
        gefunden.items(),
        key=lambda e: ABO_FOLGE.index(e[0]) if e[0] in ABO_FOLGE else len(ABO_FOLGE),
    )


class AboAbschnitt(models.Model):
    """Was eine eingelesene Dauerspender-Liste für einen Zeitraum über ein Spenden-Abo sagt
    (ADR 0272): von Monat bis Monat dieser Betrag in diesem Rhythmus – oder, ohne Betrag, „in
    diesem Zeitraum kein Abo“ (mit Rhythmus: keines in diesem Rhythmus; ohne: gar keines).
    Abschnitte desselben Rhythmus überschneiden sich nie; eine Adresse kann je Rhythmus ein Abo
    haben. Ändern nur über ``apps.adressen.abos``."""

    bankverbindung = models.ForeignKey(
        Bankverbindung, on_delete=models.CASCADE, related_name="abo_abschnitte"
    )
    von = models.DateField("Von (Monatserster)")
    bis = models.DateField("Bis (Monatsletzter)")
    rhythmus = models.CharField("Rhythmus", max_length=10, blank=True)
    betrag = models.DecimalField(
        "Betrag je Abbuchung", max_digits=10, decimal_places=2, null=True, blank=True
    )

    class Meta:
        verbose_name = "Abschnitt eines Spenden-Abos"
        verbose_name_plural = "Abschnitte der Spenden-Abos"
        ordering = ["von"]

    def __str__(self):
        return f"{self.von:%m.%Y}–{self.bis:%m.%Y}"


class AboZeitraum(models.Model):
    """Für diesen Zeitraum ist eine Dauerspender-Liste eingelesen (ADR 0272). Damit ist bekannt,
    wer dort **kein** Abo hatte: jeder, der in der Liste nicht vorkommt – gleich, in welcher
    Reihenfolge die Listen der Jahre eingelesen werden."""

    von = models.DateField("Von (Monatserster)")
    bis = models.DateField("Bis (Monatsletzter)")

    class Meta:
        verbose_name = "Eingelesener Zeitraum der Dauerspender"
        verbose_name_plural = "Eingelesene Zeiträume der Dauerspender"
        ordering = ["von"]

    def __str__(self):
        return f"{self.von:%m.%Y}–{self.bis:%m.%Y}"

    @classmethod
    def spannen(cls) -> list[tuple]:
        return list(cls.objects.values_list("von", "bis"))


auditlog.register(Bankverbindung, exclude_fields=["geaendert_am"])
auditlog.register(AboAbschnitt)
auditlog.register(Adresse, m2m_fields={"kategorien"}, exclude_fields=["geaendert_am"])
auditlog.register(AdressKategorie)
auditlog.register(AdressEinstellungen)
