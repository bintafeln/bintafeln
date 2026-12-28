"""Formulare: das öffentliche Antragsformular (in der gewählten Sprache) und die Verwaltung."""

from django import forms
from django.db import transaction
from django.utils.html import format_html

from apps.antraege import gebiet, sprachen
from apps.antraege.models import (
    Abfrage,
    Antrag,
    AntragEinstellungen,
    AntragPerson,
    AntragText,
)
from apps.ausgabe.ampel import WOCHENTAGE
from apps.core import geheimnis
from apps.core.auswahl import (
    ANREDEN,
    FAMILIENSTAENDE,
    GDB_STUFEN,
    MERKZEICHEN,
    MERKZEICHEN_CODES,
    gdb_text,
    merkzeichen_auswahl,
    merkzeichen_liste,
    mit_vorhandenem,
    staatsangehoerigkeiten,
)
from apps.core.forms import StaatAuswahl
from apps.konten.forms import DatumEingabe
from apps.kunden.models import Ausgabestelle

MAX_PERSONEN = 8
MAX_ANHAENGE = 5
MAX_ANHAENGE_VIELE = 30  # mit dem Recht „antraege.nachweise_viele“ (in der Verwaltung)
MAX_MB = 10
ANHANG_TYPEN = {"image/jpeg", "image/png", "application/pdf"}
TAGE = WOCHENTAGE[:6]  # Mo–Sa
FAMILIENSTAND_TEXT = dict(zip(FAMILIENSTAENDE, ["fs_ledig", "fs_verheiratet", "fs_partnerschaft",
                                                "fs_getrennt", "fs_geschieden", "fs_verwitwet"],
                              strict=True))  # fmt: skip


def _zahl(wert) -> int | None:
    return int(wert) if wert not in (None, "") else None


def _merkzeichen(gdb, gewaehlt) -> str:
    """Merkzeichen nur zusammen mit einem GdB über 0, in fester Reihenfolge."""
    if not _zahl(gdb):
        return ""
    return ", ".join(c for c in MERKZEICHEN_CODES if c in (gewaehlt or []))


def _merkzeichen_feld(label, choices) -> forms.MultipleChoiceField:
    return forms.MultipleChoiceField(label=label, choices=choices, required=False,
                                     widget=forms.CheckboxSelectMultiple)  # fmt: skip


class MehrereDateien(forms.ClearableFileInput):
    allow_multiple_selected = True


class MehrereDateienFeld(forms.FileField):
    widget = MehrereDateien

    def clean(self, daten, initial=None):
        if not daten:
            return super().clean(None, initial) or []
        dateien = daten if isinstance(daten, list | tuple) else [daten]
        return [super(MehrereDateienFeld, self).clean(d, initial) for d in dateien]


class AntragForm(forms.Form):
    """Baut die Felder nach den Einstellungen der Tafel und in der Sprache ``texte``."""

    def __init__(self, *args, texte: dict, einstellungen: AntragEinstellungen, **kwargs):
        super().__init__(*args, **kwargs)
        self.texte, self.e = texte, einstellungen
        t = texte
        modus = einstellungen.modus
        if modus == AntragEinstellungen.Modus.BEIDES:
            self.fields["art"] = forms.ChoiceField(
                label=t["art"], widget=forms.RadioSelect, initial=Antrag.Art.NEU,
                choices=[(Antrag.Art.NEU, t["art_neu"]),
                         (Antrag.Art.VERLAENGERUNG, t["art_verlaengerung"])],
            )  # fmt: skip
        if modus != AntragEinstellungen.Modus.NEU:
            self._feld("kundennummer", forms.CharField(max_length=20), t["kundennummer"])
        self._feld("anrede", forms.ChoiceField(choices=[
            (wert, t["keine_angabe"] if not wert else t[f"anrede_{wert.lower()}"])
            for wert, _ in ANREDEN]), t["anrede"])  # fmt: skip
        self.fields["vorname"] = forms.CharField(label=t["vorname"], max_length=100)
        self.fields["nachname"] = forms.CharField(label=t["nachname"], max_length=100)
        self._feld("geburtsdatum", forms.DateField(widget=DatumEingabe()), t["geburtsdatum"])
        for name, laenge in (("strasse", 200), ("plz", 10), ("ort", 100)):
            self._feld(name, forms.CharField(max_length=laenge), t[name], schalter="anschrift")
        self._feld("telefon", forms.CharField(max_length=50), t["telefon"])
        self._feld("email", forms.EmailField(help_text=t["email_hilfe"]), t["email"])
        familienstaende = [(w, t[FAMILIENSTAND_TEXT[w]]) for w in FAMILIENSTAENDE]
        self._feld(
            "familienstand",
            forms.ChoiceField(choices=[("", t["keine_angabe"]), *familienstaende]),
            t["familienstand"],
        )
        staaten = [(w, {"staatenlos": t["staatenlos"], "ungeklärt": t["ungeklaert"]}.get(w, n))
                   for w, n in staatsangehoerigkeiten(t["keine_angabe"])]  # fmt: skip
        self._feld("staatsangehoerigkeit", forms.ChoiceField(choices=staaten, widget=StaatAuswahl),
                   t["staatsangehoerigkeit"])  # fmt: skip
        # Grad der Behinderung als Auswahl; bei Pflicht muss „keine Behinderung“ gewählt werden
        gdb = [("0", t["behinderung_nein"])] + [(str(n), t["gdb_stufe"].format(n=n))
                                                for n in GDB_STUFEN]  # fmt: skip
        self._feld("gdb", forms.ChoiceField(choices=[("", t["keine_angabe"]), *gdb]),
                   t["behinderung"], schalter="behinderung")  # fmt: skip
        # Merkzeichen (mehrere möglich), nur zusammen mit einem GdB; auf Deutsch mit Bedeutung
        deutsch = t["merkzeichen"] == sprachen.texte("de")["merkzeichen"]
        merkzeichen = [(c, f"{c} ({b})" if deutsch else c) for c, b in MERKZEICHEN]
        if "gdb" in self.fields:
            self.fields["merkzeichen"] = _merkzeichen_feld(t["merkzeichen"], merkzeichen)
        if einstellungen.angehoerige != Abfrage.AUS:
            for n in range(1, MAX_PERSONEN + 1):
                self.fields[f"p{n}_vorname"] = forms.CharField(
                    label=t["vorname"], max_length=100, required=False)  # fmt: skip
                self.fields[f"p{n}_nachname"] = forms.CharField(
                    label=t["nachname"], max_length=100, required=False)  # fmt: skip
                self.fields[f"p{n}_geburtsdatum"] = forms.DateField(
                    label=t["geburtsdatum"], required=False, widget=DatumEingabe())  # fmt: skip
                if einstellungen.behinderung != Abfrage.AUS:
                    self.fields[f"p{n}_gdb"] = forms.ChoiceField(
                        label=t["behinderung"], choices=[("", t["keine_angabe"]), *gdb],
                        required=False)  # fmt: skip
                    self.fields[f"p{n}_merkzeichen"] = _merkzeichen_feld(t["merkzeichen"],
                                                                         merkzeichen)  # fmt: skip
                if einstellungen.staatsangehoerigkeit != Abfrage.AUS:  # nicht immer wie Person 1
                    self.fields[f"p{n}_staatsangehoerigkeit"] = forms.ChoiceField(
                        label=t["staatsangehoerigkeit"], choices=staaten, required=False,
                        widget=StaatAuswahl)  # fmt: skip
        self._feld("wochentage", forms.MultipleChoiceField(
            widget=forms.CheckboxSelectMultiple,
            choices=[(tag, t[f"tag_{tag.lower()}"]) for tag in TAGE]), t["wochentage"])  # fmt: skip
        stellen = Ausgabestelle.objects.filter(aktiv=True).values_list("name", flat=True)
        self._feld("ausgabestelle", forms.ChoiceField(
            choices=[("", t["egal"])] + [(s, s) for s in stellen]), t["ausgabestelle"])  # fmt: skip
        hilfe = t["anhaenge_hilfe"].format(anzahl=MAX_ANHAENGE, mb=MAX_MB)
        # Die Beispiele hinter dem Komma (z. B. „Personalausweis und Bescheid“) rot hervorheben,
        # damit klar ist, dass Ausweis UND Bescheid gebraucht werden.
        kopf, komma, beispiel = t["anhaenge"].partition(", ")
        label = format_html('{}, <span class="nachweis-wichtig">{}</span>', kopf, beispiel) \
            if komma else t["anhaenge"]  # fmt: skip
        self._feld("anhaenge", MehrereDateienFeld(help_text=hilfe), label)
        # Die Dateien verarbeitet apps.antraege.nachweise (sie überstehen einen Formularfehler),
        # nicht das Formular. Ob Nachweise Pflicht sind, prüft die Ansicht über die Entwürfe.
        if "anhaenge" in self.fields:
            self.nachweise_pflicht = self.fields["anhaenge"].required
            self.fields["anhaenge"].required = False
        self._feld("nachricht", forms.CharField(widget=forms.Textarea(attrs={"rows": 4}),
                                                max_length=2000), t["nachricht"])  # fmt: skip
        if einstellungen.einwilligung_abfragen:
            self.fields["einwilligung"] = forms.BooleanField(
                label=t["einwilligung"], error_messages={"required": t["fehler_einwilligung"]}
            )
        # Für Menschen unsichtbar; wer es ausfüllt, ist sehr wahrscheinlich ein Programm.
        self.fields["webseite"] = forms.CharField(required=False, label="Webseite")
        for feld in self.fields.values():
            feld.error_messages.update(
                {
                    "required": feld.error_messages.get("required")
                    if feld.label == t["einwilligung"]
                    else t["fehler_pflicht"],
                    "invalid": t["fehler_email"]
                    if isinstance(feld, forms.EmailField)
                    else t["fehler_datum"],
                    "invalid_choice": t["fehler_auswahl"],
                    "max_length": t["fehler_formular"],
                }
            )
        # Pflicht-Häkchen zu den Erklärungen, je nach Einstellung (Vorgabe: alle)
        for name, abfragen in (
            ("datenschutz_bestaetigt", einstellungen.datenschutz_abfragen),
            ("einverstaendnis_bestaetigt", einstellungen.einverstaendnis_abfragen),
        ):
            if abfragen:
                self.fields[name] = forms.BooleanField(
                    label=t[name], error_messages={"required": t["fehler_bestaetigen"]}
                )
        # Voraussetzungen und Erklärungen (z. B. Flyer): Pflicht-Häkchen mit gleichem Rahmen
        for name, abfragen, was in (
            (
                "voraussetzungen_bestaetigt",
                einstellungen.voraussetzungen_abfragen,
                "voraussetzungen",
            ),
            ("erklaerungen_bestaetigt", einstellungen.erklaerungen_abfragen, "erklaerungen"),
        ):
            if abfragen:
                self.fields[name] = forms.BooleanField(
                    label=t["gelesen_bestaetigt"].format(was=t[was]),
                    error_messages={"required": t["fehler_bestaetigen"]},
                )

    def _feld(self, name, feld, label, schalter=None):
        abfrage = getattr(self.e, schalter or name)
        if abfrage == Abfrage.AUS:
            return
        feld.label, feld.required = label, abfrage == Abfrage.PFLICHT
        self.fields[name] = feld

    @property
    def personen_zeilen(self):
        """Je weitere Person ihre Felder (Staatsangehörigkeit und GdB nur, wenn abgefragt)."""
        if "p1_vorname" not in self.fields:
            return []

        def wenn(name):
            return self[name] if name in self.fields else None

        return [
            (n, self.texte["person_n"].format(n=n), self[f"p{n}_vorname"],
             self[f"p{n}_nachname"], self[f"p{n}_geburtsdatum"],
             wenn(f"p{n}_staatsangehoerigkeit"), wenn(f"p{n}_gdb"), wenn(f"p{n}_merkzeichen"))
            for n in range(1, MAX_PERSONEN + 1)
        ]  # fmt: skip

    @property
    def ist_bot(self) -> bool:
        return bool(self.data.get("webseite"))

    def art(self) -> str:
        if self.e.modus == AntragEinstellungen.Modus.BEIDES:
            return self.cleaned_data["art"]
        return self.e.modus

    def clean(self):
        daten = super().clean()
        t = self.texte
        for n in range(1, MAX_PERSONEN + 1):
            # Nachname und Staatsangehörigkeit sind per JavaScript von der Hauptperson vorbelegt und
            # zählen deshalb NICHT als „Zeile angefangen" – sonst müsste man für jede vorbelegte
            # Zeile einen Vornamen eintragen (und könnte den Antrag nicht absenden). Angefangen ist
            # eine weitere Person erst mit Geburtsdatum oder einer Behinderungsangabe.
            angefangen = any(daten.get(f"p{n}_{feld}")
                             for feld in ("geburtsdatum", "gdb", "merkzeichen"))  # fmt: skip
            if angefangen and not daten.get(f"p{n}_vorname"):
                self.add_error(f"p{n}_vorname", t["fehler_pflicht"])
        # Hochladen/Prüfen/Behalten der Nachweise macht apps.antraege.nachweise, nicht das Formular
        if (
            self.e.gebiet_pruefen == AntragEinstellungen.Gebiet.SPERREN
            and gebiet.passt(self.e, daten.get("plz"), daten.get("ort")) is False
        ):
            self.add_error("plz", t["fehler_gebiet"].format(gebiet=gebiet.name(self.e)))
        return daten

    @transaction.atomic
    def speichern(self, sprache: str) -> Antrag:
        d = self.cleaned_data
        art = self.art()
        antrag = Antrag.objects.create(
            art=art,
            sprache=sprache,
            kundennummer=d.get("kundennummer", "") if art == Antrag.Art.VERLAENGERUNG else "",
            **{
                feld: d.get(feld) or ("" if feld != "geburtsdatum" else None)
                for feld in (
                    "anrede",
                    "vorname",
                    "nachname",
                    "geburtsdatum",
                    "strasse",
                    "plz",
                    "ort",
                    "telefon",
                    "email",
                    "familienstand",
                    "staatsangehoerigkeit",
                    "ausgabestelle",
                    "nachricht",
                )
            },  # fmt: skip
            wochentage=", ".join(d.get("wochentage") or []),
            gdb=_zahl(d.get("gdb")),
            merkzeichen=_merkzeichen(d.get("gdb"), d.get("merkzeichen")),
            einwilligung_bestaetigt=bool(d.get("einwilligung")),
            datenschutz_bestaetigt=bool(d.get("datenschutz_bestaetigt")),
            voraussetzungen_bestaetigt=bool(d.get("voraussetzungen_bestaetigt")),
            erklaerungen_bestaetigt=bool(d.get("erklaerungen_bestaetigt")),
            einverstaendnis_bestaetigt=bool(d.get("einverstaendnis_bestaetigt")),
        )
        for n in range(1, MAX_PERSONEN + 1):
            if d.get(f"p{n}_vorname"):
                AntragPerson.objects.create(
                    antrag=antrag,
                    vorname=d[f"p{n}_vorname"],
                    nachname=d.get(f"p{n}_nachname", ""),
                    geburtsdatum=d.get(f"p{n}_geburtsdatum"),
                    staatsangehoerigkeit=d.get(f"p{n}_staatsangehoerigkeit") or "",
                    gdb=_zahl(d.get(f"p{n}_gdb")),
                    merkzeichen=_merkzeichen(d.get(f"p{n}_gdb"), d.get(f"p{n}_merkzeichen")),
                )
        # Die hochgeladenen Nachweise hängt die Ansicht über apps.antraege.nachweise an (sie
        # überstehen einen Formularfehler); hier wird nur der Antrag selbst gespeichert.
        return antrag


# --- Verwaltung -------------------------------------------------------------------------


SCHLUESSEL_MINDESTENS = 20  # kürzer ist kein API-Schlüssel, sondern ein Vertipper


class GespeicherterSchluessel(forms.PasswordInput):
    """Eingabefeld für einen schon gespeicherten Schlüssel: davor ein gesperrtes Feld mit
    Sternchen – man sieht, dass einer da ist, aber nie, welcher."""

    def render(self, name, value, attrs=None, renderer=None):
        from django.utils.safestring import mark_safe

        sterne = (
            '<span class="schluessel-stand"><input type="text" class="schluessel-gespeichert" '
            'value="●●●●●●●●●●●●●●●●" disabled aria-label="Ein Schlüssel ist gespeichert">'
            '<span class="marke-ok">gespeichert</span></span>'
        )
        # im eigenen <span>: sonst blendet die Regel für data-zeigen-bei das ganze Feld aus
        eingabe = super().render(name, value, attrs, renderer)
        return mark_safe(f'{sterne}<span class="schluessel-neu">{eingabe}</span>')  # noqa: S308


class KiSchluesselForm(forms.ModelForm):
    """Der eine API-Schlüssel für alle KI-Übersetzungen („Einstellungen → Systemsteuerung →
    Übersetzungen“). Ein gespeicherter Schlüssel ändert sich nur mit dem Häkchen dazu."""

    ki_schluessel = forms.CharField(
        label="API-Schlüssel für die KI-Übersetzung (Claude)", required=False, strip=True,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password",
                                          "data-autosave-spaet": ""}),
        help_text="Eigener Schlüssel von console.anthropic.com. Er wird verschlüsselt gespeichert "
        "und nie wieder angezeigt. Übersetzt werden nur die eigenen Texte, nie Angaben aus "
        "Anträgen.",
    )  # fmt: skip
    # Nur mit gespeichertem Schlüssel (sonst entfernt): ohne dieses Häkchen ändert nichts den
    # Schlüssel – ein versehentlich getippter Buchstabe darf ihn nicht überschreiben.
    ki_schluessel_aendern = forms.BooleanField(
        label="Gespeicherten API-Schlüssel ersetzen oder löschen", required=False,
        help_text="Nur anhaken, wenn Sie einen neuen Schlüssel eintragen oder den gespeicherten "
        "löschen wollen. Ohne dieses Häkchen bleibt der gespeicherte Schlüssel, was auch immer "
        "eingegeben wird.",
    )  # fmt: skip
    ki_schluessel_loeschen = forms.BooleanField(
        label="Gespeicherten Schlüssel löschen", required=False,
        help_text="Wirkt nur zusammen mit dem Häkchen darüber. Danach gibt es keine "
        "KI-Übersetzung mehr, bis ein neuer Schlüssel eingetragen ist.",
    )  # fmt: skip

    class Meta:
        model = AntragEinstellungen
        fields = []

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.schluessel_da = bool(self.instance.ki_schluessel_verschluesselt)
        if self.schluessel_da:
            # Sternchen zeigen, dass einer gespeichert ist; das Eingabefeld erscheint erst mit
            # dem Häkchen „ersetzen oder löschen“ (zeigen_bei.js; ohne JavaScript bleibt es da,
            # geändert wird trotzdem nur mit Häkchen).
            feld = self.fields["ki_schluessel"]
            feld.widget = GespeicherterSchluessel(attrs={
                **feld.widget.attrs, "data-zeigen-bei": "ki_schluessel_aendern=on",
                "placeholder": "Neuen Schlüssel hier eintragen",
            })  # fmt: skip
            feld.help_text = (
                "Ein Schlüssel ist gespeichert (verschlüsselt, er wird nie angezeigt). Bitte hier "
                "nichts ändern: Ersetzt oder gelöscht wird er nur mit dem Häkchen darunter."
            )
        else:
            del self.fields["ki_schluessel_aendern"], self.fields["ki_schluessel_loeschen"]

    def _darf_aendern(self) -> bool:
        return not self.schluessel_da or bool(self.cleaned_data.get("ki_schluessel_aendern"))

    def clean(self):
        daten = super().clean()
        neu = daten.get("ki_schluessel") or ""
        gilt = neu and self._darf_aendern() and not daten.get("ki_schluessel_loeschen")
        if gilt and (len(neu) < SCHLUESSEL_MINDESTENS or any(z.isspace() for z in neu)):
            self.add_error(
                "ki_schluessel",
                "Das sieht nicht nach einem API-Schlüssel aus (zu kurz oder mit Leerzeichen). "
                "Gespeichert wurde nichts.",
            )
        return daten

    def save(self, commit=True):
        instanz = super().save(commit=False)
        if not self._darf_aendern():
            pass  # ohne Häkchen bleibt der gespeicherte Schlüssel, was auch immer im Feld steht
        elif self.cleaned_data.get("ki_schluessel_loeschen"):
            instanz.ki_schluessel_verschluesselt = ""
        elif self.cleaned_data.get("ki_schluessel"):
            instanz.ki_schluessel_verschluesselt = geheimnis.verschluesseln(
                self.cleaned_data["ki_schluessel"]
            )
        if commit:
            instanz.save(update_fields=["ki_schluessel_verschluesselt"])
        return instanz


class EinstellungenForm(forms.ModelForm):
    # Links ohne Schema (z. B. "tafel.example.org/datenschutz") als https lesen.
    datenschutz_url = forms.URLField(
        label="Link zur Datenschutzerklärung", required=False, assume_scheme="https"
    )
    impressum_url = forms.URLField(
        label="Link zum Impressum", required=False, assume_scheme="https"
    )
    erklaerungen_url = forms.URLField(
        label="Link zu Erklärungen", required=False, assume_scheme="https",
        help_text=AntragEinstellungen._meta.get_field("erklaerungen_url").help_text,
    )  # fmt: skip
    voraussetzungen_url = forms.URLField(
        label="Link zu Voraussetzungen", required=False, assume_scheme="https",
        help_text=AntragEinstellungen._meta.get_field("voraussetzungen_url").help_text,
    )  # fmt: skip

    einverstaendnis_url = forms.URLField(
        label="Link zur Einverständniserklärung", required=False, assume_scheme="https",
        help_text=AntragEinstellungen._meta.get_field("einverstaendnis_url").help_text,
    )  # fmt: skip

    class Meta:
        model = AntragEinstellungen
        fields = [
            "aktiv", "modus", "erste_nummer", *AntragEinstellungen.FELDER,
            "einwilligung_abfragen", "datenschutz_abfragen", "einverstaendnis_abfragen",
            "voraussetzungen_abfragen", "erklaerungen_abfragen",
            "gebiet_pruefen", "gebiet_plz", "gebiet_orte", "gebiet_name", "ausland",
            "datenschutz_url",
            "impressum_url", "erklaerungen_url", "voraussetzungen_url", "einverstaendnis_url",
            "kopf_zeigen", "ueberschrift_zeigen", "fuss_zeigen", "ausweis_pruefen",
            "eigenes_css",
            "neu_nach_tagen", "neu_nach_stunden", "erledigt_nach_tagen", "papierkorb_nach_tagen",
            "max_je_stunde",
        ]  # fmt: skip
        widgets = {
            "eigenes_css": forms.Textarea(attrs={"rows": 4, "class": "html-eingabe"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["neu_nach_stunden"].required = False

    def clean_neu_nach_stunden(self):
        return self.cleaned_data.get("neu_nach_stunden") or 0


def _html_feld(zeilen=8):
    return forms.Textarea(attrs={"rows": zeilen, "class": "html-eingabe", "dir": "auto",
                                 "data-editor": ""})  # fmt: skip


class TextForm(forms.ModelForm):
    class Meta:
        model = AntragText
        fields = ["kopf", "ueberschrift", "einleitung", "anhaenge_hinweis", "bestaetigung",
                  "mail_betreff", "mail_text", "fuss"]  # fmt: skip
        widgets = {
            "kopf": _html_feld(4),
            "fuss": _html_feld(4),
            "anhaenge_hinweis": _html_feld(3),
            "einleitung": _html_feld(),
            "bestaetigung": _html_feld(),
            "mail_text": _html_feld(10),
        }
        help_texts = {
            "kopf": "Steht ganz oben unter der Kopfzeile, auf allen Seiten des Formulars, z. B. "
            "ein Bild oder ein farbiges Band. Leer in einer Sprache = der deutsche. Platzhalter: "
            "{tafel}.",
            "fuss": "Steht ganz unten über der Fußzeile, z. B. Anschrift, Öffnungszeiten, "
            "Telefon. Leer in einer Sprache = der deutsche. Platzhalter: {tafel}.",
            "ueberschrift": "Ob sie erscheint, stellen Sie unter „Anträge einstellen“ ein.",
            "einleitung": "Steht über dem Formular. Platzhalter: {tafel}.",
            "anhaenge_hinweis": "Steht über dem Feld für die Nachweise, z. B. welche Unterlagen "
            "nötig sind. Leer in einer Sprache = der deutsche Hinweis.",
            "bestaetigung": "Erscheint nach dem Absenden. Platzhalter: {tafel} (die Antragsnummer "
            "zeigt die Seite bewusst nicht).",
            "mail_betreff": "Platzhalter: {tafel}.",
            "mail_text": "Ganzer Inhalt der Antwortmail, wenn ausgefüllt (sonst: Anrede, "
            "„Ihr Antrag ist eingegangen“, Text nach dem Absenden, Gruß). Platzhalter: {vorname}, "
            "{nachname}, {tafel}. Die Antragsnummer steht nie in der Mail. Die Mail kommt auf "
            "Deutsch und darunter in der Sprache zur angegebenen Staatsangehörigkeit.",
        }


class MerkzeichenMixin:
    """Merkzeichen als Mehrfachauswahl; gespeichert als Text „G, B“."""

    def _merkzeichen_einrichten(self):
        self.fields["merkzeichen"] = forms.MultipleChoiceField(
            label="Merkzeichen", required=False, widget=forms.CheckboxSelectMultiple,
            choices=[(c, f"{c} ({b})") for c, b in merkzeichen_auswahl(self.instance.merkzeichen)],
            initial=merkzeichen_liste(self.instance.merkzeichen),
        )  # fmt: skip

    def clean_merkzeichen(self):
        return ", ".join(merkzeichen_liste(", ".join(self.cleaned_data["merkzeichen"])))


def _gdb_feld() -> forms.TypedChoiceField:
    return forms.TypedChoiceField(
        label="Behinderung", required=False, coerce=int, empty_value=None,
        choices=[("", "keine Angabe")] + [(n, gdb_text(n)) for n in [0, *GDB_STUFEN]],
    )  # fmt: skip


class AntragBearbeitenForm(MerkzeichenMixin, forms.ModelForm):
    """Angaben eines Antrags korrigieren (Büro, Admin); Auswahl statt Freitext wie im Formular."""

    laufnummer = forms.IntegerField(
        label="Antragsnummer", min_value=1,
        help_text="Eindeutige Nummer des Antrags; eine schon vergebene wird abgelehnt.",
    )  # fmt: skip
    anrede = forms.ChoiceField(label="Anrede", required=False, choices=ANREDEN)
    familienstand = forms.ChoiceField(label="Familienstand", required=False)
    staatsangehoerigkeit = forms.ChoiceField(
        label="Staatsangehörigkeit", required=False, widget=StaatAuswahl
    )
    gdb = _gdb_feld()

    class Meta:
        model = Antrag
        fields = [
            "laufnummer", "art", "kundennummer", "anrede", "vorname", "nachname", "geburtsdatum",
            "strasse", "plz", "ort", "telefon", "email", "familienstand", "staatsangehoerigkeit",
            "gdb", "merkzeichen", "wochentage", "ausgabestelle", "nachricht",
        ]  # fmt: skip
        widgets = {"geburtsdatum": DatumEingabe(), "nachricht": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        a = self.instance
        self.fields["anrede"].choices = mit_vorhandenem(ANREDEN, a.anrede)
        self.fields["familienstand"].choices = mit_vorhandenem(
            [("", "—")] + [(f, f) for f in FAMILIENSTAENDE], a.familienstand
        )
        self.fields["staatsangehoerigkeit"].choices = mit_vorhandenem(
            staatsangehoerigkeiten(), a.staatsangehoerigkeit
        )
        self._merkzeichen_einrichten()


class AufnahmeDatenForm(forms.ModelForm):
    """Aufnahme-Assistent, Schritt „Daten abgleichen“ bei einem neuen Kunden: die Angaben des
    Antrags gleich dort korrigieren (statt erst unter „Antrag bearbeiten“). Die Felder sind die aus
    ``aufnahme.FELDER``; Auswahl statt Freitext wie im Antrag."""

    anrede = forms.ChoiceField(label="Anrede", required=False, choices=ANREDEN)
    familienstand = forms.ChoiceField(label="Familienstand", required=False)
    staatsangehoerigkeit = forms.ChoiceField(
        label="Staatsangehörigkeit", required=False, widget=StaatAuswahl
    )

    class Meta:
        model = Antrag
        fields = [
            "anrede", "vorname", "nachname", "geburtsdatum", "strasse", "plz", "ort", "telefon",
            "email", "familienstand", "staatsangehoerigkeit",
        ]  # fmt: skip
        widgets = {"geburtsdatum": DatumEingabe()}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        a = self.instance
        self.fields["anrede"].choices = mit_vorhandenem(ANREDEN, a.anrede)
        self.fields["familienstand"].choices = mit_vorhandenem(
            [("", "—")] + [(f, f) for f in FAMILIENSTAENDE], a.familienstand
        )
        self.fields["staatsangehoerigkeit"].choices = mit_vorhandenem(
            staatsangehoerigkeiten(), a.staatsangehoerigkeit
        )


class AntragPersonForm(MerkzeichenMixin, forms.ModelForm):
    staatsangehoerigkeit = forms.ChoiceField(
        label="Staatsangehörigkeit", required=False, widget=StaatAuswahl
    )

    gdb = _gdb_feld()

    class Meta:
        model = AntragPerson
        fields = [
            "vorname",
            "nachname",
            "geburtsdatum",
            "staatsangehoerigkeit",
            "gdb",
            "merkzeichen",
        ]
        widgets = {"geburtsdatum": DatumEingabe()}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["staatsangehoerigkeit"].choices = mit_vorhandenem(
            staatsangehoerigkeiten(), self.instance.staatsangehoerigkeit
        )
        self._merkzeichen_einrichten()

    def has_changed(self):
        """Neue Zeilen sind mit Nachname und Staatsangehörigkeit vorbelegt: ohne Vorname gilt
        eine neue Zeile als leer und wird nicht gespeichert (wie im Aufnahme-Assistenten)."""
        if not self.instance.pk and not str(self.data.get(self.add_prefix("vorname"), "")).strip():
            return False
        return super().has_changed()


AntragPersonenFormset = forms.inlineformset_factory(
    Antrag, AntragPerson, form=AntragPersonForm, extra=2, can_delete=True
)
