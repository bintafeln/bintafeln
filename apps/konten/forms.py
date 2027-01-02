import re

from django import forms
from django.contrib.auth import authenticate, get_user_model
from django.utils.html import format_html
from django_otp import devices_for_user, match_token, user_has_device

from apps.core.auswahl import ANREDEN, FUEHRERSCHEINKLASSEN, mit_vorhandenem
from apps.konten import passwort_regeln, verwaltung, zwei_faktor
from apps.konten.models import (
    AnmeldeEinstellungen,
    Dokument,
    DokumentKategorie,
    PersonalEinstellungen,
    Schulung,
    Stammdaten,
)
from apps.konten.zwei_faktor import code_bereinigen


def _ohne_leer(text: str) -> str:
    """Zum Vergleich von Namen: ohne Leerzeichen um Punkte, ohne Groß/Klein."""
    return re.sub(r"\s*\.\s*", ".", text.strip()).casefold()


def _hinweis_leerzeichen(passwort: str) -> str:
    """Erklärt bei einer gescheiterten Anmeldung ein Leerzeichen im Passwort, das man nicht sieht –
    am iPad setzt die Tastatur nach einem Punkt oft eines."""
    if passwort != passwort.strip() or re.search(r"\.\s", passwort):
        return (" Achtung: Im eingegebenen Passwort steht ein Leerzeichen (z. B. nach einem Punkt"
                " oder am Ende). Das fügt die Tastatur am iPad oft von selbst ein – bitte ohne"
                " Leerzeichen eingeben.")  # fmt: skip
    return ""


class AnmeldeForm(forms.Form):
    """Erster Schritt der Anmeldung: Benutzername und Passwort.

    Hat der Benutzer ein bestätigtes Zwei-Faktor-Gerät und ist dieser Browser kein vertrautes
    Gerät, folgt ein zweiter Schritt mit dem Code (``ZweiterSchrittForm``).
    """

    # Ohne Autokorrektur und automatische Großschreibung: Das iPad macht sonst z. B. aus
    # „St.Gertrud“ ein „St. Gertrud“ (Leerzeichen nach dem Punkt), und die Anmeldung scheitert.
    _OHNE_KORREKTUR = {"autocapitalize": "none", "autocorrect": "off", "spellcheck": "false"}
    username = forms.CharField(label="Benutzername", max_length=150, widget=forms.TextInput(
        attrs={**_OHNE_KORREKTUR, "autocomplete": "username"}))  # fmt: skip
    password = forms.CharField(label="Passwort", strip=False, widget=forms.PasswordInput(
        attrs={**_OHNE_KORREKTUR, "autocomplete": "current-password"}))  # fmt: skip

    fehler = "Benutzername oder Passwort ist falsch."
    gesperrt = ("Zu viele falsche Versuche. Bitte {minuten} Minuten warten und dann erneut "
                "anmelden.")  # fmt: skip
    zugang_gesperrt = ("Dieser Online-Zugang ist zurzeit gesperrt. Bitte an die Verwaltung "
                       "wenden.")  # fmt: skip

    def __init__(self, request=None, *args, **kwargs):
        self.request = request
        self.benutzer = None
        self.geraet = None  # bei vertrautem Gerät: dieses gilt als zweiter Faktor
        self.braucht_code = False
        super().__init__(*args, **kwargs)
        self.fields["username"].help_text = "Am Tablet einer Ausgabestelle: deren Name."

    @staticmethod
    def benutzername(eingabe: str) -> str:
        """Der Name einer Ausgabestelle mit eigenem Konto steht für dessen Benutzernamen."""
        from apps.kunden.models import Ausgabestelle

        model = get_user_model()
        if model.objects.filter(username__iexact=eingabe).exists():
            return eingabe
        # Leerzeichen um einen Punkt (oft von der Autokorrektur eingefügt) zählen nicht
        ohne = re.sub(r"\s*\.\s*", ".", eingabe.strip())
        if ohne != eingabe and model.objects.filter(username__iexact=ohne).exists():
            return ohne
        vergleich = _ohne_leer(eingabe)
        for stelle in Ausgabestelle.objects.filter(konto__isnull=False).select_related("konto"):
            if (
                _ohne_leer(stelle.name) == vergleich
                or stelle.name.casefold() == eingabe.strip().casefold()
            ):
                return stelle.konto.username
        return eingabe

    def clean(self):
        from apps.konten import anmeldesperre

        daten = super().clean()
        benutzername, passwort = daten.get("username"), daten.get("password")
        if not benutzername or not passwort:
            return daten
        benutzername = self.benutzername(benutzername)
        # Zahl der Fehlversuche und Dauer der Sperre stellt die Tafel ein (ADR 0120)
        if anmeldesperre.ist_gesperrt(benutzername) or anmeldesperre.adresse_gesperrt(self.request):
            raise forms.ValidationError(self.gesperrt.format(minuten=anmeldesperre.minuten()))
        benutzer = authenticate(self.request, username=benutzername, password=passwort)
        if benutzer is None:
            anmeldesperre.fehlversuch(benutzername)
            anmeldesperre.adresse_fehlversuch(self.request)
            raise forms.ValidationError(self.fehler + _hinweis_leerzeichen(passwort))
        anmeldesperre.aufheben(benutzername)
        # Online-Zugang einzeln gesperrt (ADR 0114): Passwort stimmt, aber Anmeldung ist für diese
        # Person vorübergehend abgestellt. Kein Fehlversuch – deshalb erst nach dem Zurücksetzen.
        if getattr(benutzer, "zugang_gesperrt", False):
            raise forms.ValidationError(self.zugang_gesperrt)
        if user_has_device(benutzer):
            if zwei_faktor.vertrautes_geraet(self.request, benutzer):
                # Vertrautes Gerät: angemeldet wie mit Code (Gerät für django-otp)
                self.geraet = zwei_faktor.app_geraet(benutzer) or next(
                    iter(devices_for_user(benutzer)), None
                )
            else:
                self.braucht_code = True
        self.benutzer = benutzer
        return daten


class ZweiterSchrittForm(forms.Form):
    """Zweiter Schritt: Code aus der Authenticator-App oder ein Notfallcode."""

    otp_token = forms.CharField(
        label="Zwei-Faktor-Code",
        max_length=16,
        widget=forms.TextInput(
            attrs={"autocomplete": "one-time-code", "inputmode": "numeric", "autofocus": True}
        ),  # fmt: skip
        help_text="Code aus der Authenticator-App oder ein Notfallcode.",
    )
    vertrauen = forms.BooleanField(label="Diesem Gerät vertrauen", required=False)

    fehler = "Der Code ist falsch oder abgelaufen."

    def __init__(self, benutzer, *args, **kwargs):
        self.benutzer = benutzer
        self.geraet = None
        super().__init__(*args, **kwargs)
        tage = zwei_faktor.vertrauen_tage()
        if tage:
            self.fields[
                "vertrauen"
            ].label = f"Diesem Gerät {tage} Tag{'e' if tage != 1 else ''} vertrauen"
            self.fields["vertrauen"].help_text = ("Dann ist auf diesem Browser so lange kein "
                                                 "Zwei-Faktor-Code nötig. Nicht an fremden oder "
                                                 "öffentlichen Geräten!")  # fmt: skip
        else:
            del self.fields["vertrauen"]

    def clean_otp_token(self):
        code = code_bereinigen(self.cleaned_data.get("otp_token"))
        self.geraet = match_token(self.benutzer, code) if code else None
        if self.geraet is None:
            raise forms.ValidationError(self.fehler)
        return code


class AnmeldeEinstellungenForm(forms.ModelForm):
    class Meta:
        model = AnmeldeEinstellungen
        fields = ["vertrauen_tage", "stellen_zwei_faktor", "fehlversuche", "sperre_minuten",
                  "ueberraschungen", "schmuck_prozent", "protokoll_tage"]  # fmt: skip


class CodeForm(forms.Form):
    code = forms.CharField(
        label="Code",
        max_length=20,
        widget=forms.TextInput(
            attrs={"autocomplete": "one-time-code", "inputmode": "numeric", "autofocus": True}
        ),
    )


class MitarbeiterForm(forms.ModelForm):
    """Konto anlegen oder bearbeiten. Rollen kommen als Häkchen dazu."""

    rollen = forms.MultipleChoiceField(
        label="Rollen", required=False, widget=forms.CheckboxSelectMultiple
    )
    zugang = forms.ChoiceField(
        label="Zugang",
        choices=[
            ("startpasswort", "Startpasswort anzeigen und persönlich weitergeben"),
            ("einladung", "Einladung per Mail mit Link zum Passwort-Festlegen"),
        ],
        initial="startpasswort",
        widget=forms.RadioSelect,
    )

    class Meta:
        model = get_user_model()
        fields = [
            "username",
            "first_name",
            "last_name",
            "email",
            "beschaeftigung",
            "ausgabestellen",
            "ausgabetage",
        ]
        help_texts = {"username": "Zum Anmelden. Buchstaben, Ziffern und @ . + - _"}
        widgets = {"ausgabestellen": forms.CheckboxSelectMultiple}

    ausgabetage = forms.MultipleChoiceField(
        label="Ausgabetage", required=False, widget=forms.CheckboxSelectMultiple,
        help_text="An welchen Tagen die Person meist arbeitet; die Kundenliste startet mit diesem "
        "Tag.",
    )  # fmt: skip

    def __init__(self, *args, verwalter, mail_moeglich=False, **kwargs):
        from apps.ausgabe.ampel import WOCHENTAGE

        super().__init__(*args, **kwargs)
        self.verwalter = verwalter
        # Die Seite speichert sofort (ADR 0145); ein halb getippter Benutzername darf nicht
        # gespeichert werden, deshalb erst beim Verlassen des Feldes
        self.fields["username"].widget.attrs["data-autosave-spaet"] = ""
        self.fields["ausgabetage"].choices = [(t, t) for t in WOCHENTAGE]
        self.initial["ausgabetage"] = [
            t.strip() for t in (self.instance.ausgabetage or "").split(",") if t.strip()
        ]
        if self.instance.pk or not mail_moeglich:
            del self.fields["zugang"]
        self.fields["rollen"].choices = [(r, r) for r in verwaltung.vergebbare_rollen(verwalter)]
        if self.instance.pk:
            self.fields["rollen"].initial = list(
                self.instance.groups.values_list("name", flat=True)
            )

    def clean(self):
        daten = super().clean()
        if daten.get("zugang") == "einladung" and not daten.get("email"):
            self.add_error(
                "email", "Für eine Einladung per Mail bitte eine E-Mail-Adresse angeben."
            )
        # Jedes Mitarbeiter-Konto braucht mindestens eine Rolle (ADR 0097); nicht vergebbare
        # Rollen, die schon gesetzt sind, zählen mit.
        gewaehlt = set(daten.get("rollen") or [])
        behalten = (
            set(self.instance.groups.values_list("name", flat=True))
            - set(verwaltung.vergebbare_rollen(self.verwalter))
            if self.instance.pk
            else set()
        )
        if not gewaehlt and not behalten:
            self.add_error("rollen", "Bitte mindestens eine Rolle wählen.")
        return daten

    def clean_ausgabetage(self):
        from apps.ausgabe.ampel import WOCHENTAGE

        return ", ".join(t for t in WOCHENTAGE if t in self.cleaned_data["ausgabetage"])

    def clean_username(self):
        name = self.cleaned_data["username"]
        andere = get_user_model().objects.filter(username__iexact=name)
        if andere.exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Dieser Benutzername ist bereits vergeben.")
        return name


class DatumEingabe(forms.DateInput):
    """Datumsfeld zum Tippen im Format TT.MM.JJJJ mit zuschaltbarem Kalender (static/js/datum.js
    hängt einen 📅-Knopf an, der den gewohnten Browser-Kalender öffnet). So muss niemand den
    Kalender benutzen, kann es aber. Der Server nimmt „15.03.1980“ wie „1980-03-15“ an (de-de)."""

    input_type = "text"

    def __init__(self, attrs=None, **kwargs):
        basis = {"class": "datum", "data-datum": "", "placeholder": "TT.MM.JJJJ",
                 "autocomplete": "off", "maxlength": "10", "size": "10"}  # fmt: skip
        if attrs:
            basis.update(attrs)
        super().__init__(attrs=basis, format="%d.%m.%Y", **kwargs)

    def value_from_datadict(self, data, files, name):
        # „30062026“, „30.06.26“ usw. wie „30.06.2026“ annehmen (ADR 0198)
        from apps.core import datumstext

        wert = super().value_from_datadict(data, files, name)
        return datumstext.deutsch(wert) if isinstance(wert, str) and wert.strip() else wert


class StammdatenForm(forms.ModelForm):
    """Feste Werte und registrierte Mitarbeitende immer als Auswahl, nie als Freitext."""

    anrede = forms.ChoiceField(label="Anrede", required=False)
    fs_klassen = forms.MultipleChoiceField(
        label="Führerscheinklassen",
        required=False,
        choices=[(k, k) for k in FUEHRERSCHEINKLASSEN],
        widget=forms.CheckboxSelectMultiple(attrs={"class": "klassen"}),
    )
    fs_gesehen_von = forms.ChoiceField(label="Gesehen von", required=False)

    class Meta:
        model = Stammdaten
        fields = [
            "anrede", "geburtsdatum", "strasse", "plz", "ort", "telefon", "handy",
            "notfall_name", "notfall_telefon", "eintritt", "austritt", "bemerkung",
            "fs_klassen", "fs_gueltig_bis", "fs_gesehen_am", "fs_gesehen_von",
            "ifsg_erstbelehrung_am", "ifsg_belehrung_am",
        ]  # fmt: skip
        widgets = {
            "geburtsdatum": DatumEingabe(),
            "eintritt": DatumEingabe(),
            "austritt": DatumEingabe(),
            "fs_gueltig_bis": DatumEingabe(),
            "fs_gesehen_am": DatumEingabe(),
            "ifsg_erstbelehrung_am": DatumEingabe(),
            "ifsg_belehrung_am": DatumEingabe(),
            "bemerkung": forms.Textarea(attrs={"rows": 3}),
        }

    # Abschnitte für die Anzeige (Feldnamen in Reihenfolge).
    ABSCHNITTE = [
        ("Nummer", ["personalnummer"]),
        ("Person", ["anrede", "geburtsdatum", "eintritt", "austritt"]),
        ("Kontakt", ["strasse", "plz", "ort", "telefon", "handy"]),
        ("Notfallkontakt", ["notfall_name", "notfall_telefon"]),
        ("Führerschein", ["fs_klassen", "fs_gueltig_bis", "fs_gesehen_am", "fs_gesehen_von"]),
        ("Belehrung nach Infektionsschutzgesetz", ["ifsg_erstbelehrung_am", "ifsg_belehrung_am"]),
        ("Sonstiges", ["bemerkung"]),
    ]

    # Diese Angaben stehen auch in der Adresse der Person (ADR 0097). Im Adressbuch werden sie
    # dort bearbeitet; der Stammdaten-Teil der Adress-Maske lässt sie deshalb weg.
    ADRESSFELDER = ("anrede", "geburtsdatum", "strasse", "plz", "ort", "telefon", "handy")

    def __init__(self, *args, angemeldet=None, nummer_erlaubt=False, ohne_adresse=False,
                 **kwargs):  # fmt: skip
        super().__init__(*args, **kwargs)
        s = self.instance
        if ohne_adresse:
            for name in self.ADRESSFELDER:
                del self.fields[name]
        if nummer_erlaubt:
            self.fields["personalnummer"] = forms.IntegerField(
                label="Mitarbeiternummer", required=False, min_value=1,
                help_text="Leer lassen: wird automatisch vergeben. Muss eindeutig sein. "
                "Ist die Person Vereinsmitglied, zählt stattdessen die Mitgliedsnummer.",
            )  # fmt: skip
            self.initial["personalnummer"] = s.personalnummer
        if "anrede" in self.fields:
            self.fields["anrede"].choices = mit_vorhandenem(ANREDEN, s.anrede)
        vorhanden = [k.strip() for k in s.fs_klassen.split(",") if k.strip()]
        self.initial["fs_klassen"] = vorhanden
        # Gespeicherte Klassen, die nicht (mehr) in der Liste stehen, bleiben wählbar.
        self.fields["fs_klassen"].choices = [(k, k) for k in FUEHRERSCHEINKLASSEN] + [
            (k, k) for k in vorhanden if k not in FUEHRERSCHEINKLASSEN
        ]
        namen = [str(b) for b in get_user_model().objects.filter(is_active=True).order_by(
            "last_name", "first_name", "username")]  # fmt: skip
        self.fields["fs_gesehen_von"].choices = mit_vorhandenem(
            [("", "—")] + [(n, n) for n in namen], s.fs_gesehen_von
        )
        if not s.fs_gesehen_von and angemeldet is not None:
            self.initial["fs_gesehen_von"] = str(angemeldet)  # vorbelegt: wer gerade einträgt

    def clean_fs_klassen(self):
        return ", ".join(self.cleaned_data["fs_klassen"])

    def clean_personalnummer(self):
        # Eigener Nummernkreis (ADR 0116): nur gegen andere Personalnummern prüfen, nicht gegen
        # Mitgliedsnummern – beide dürfen dieselbe Zahl führen.
        from apps.konten.models import Stammdaten

        n = self.cleaned_data.get("personalnummer")
        if n is None:
            return n
        if Stammdaten.objects.filter(personalnummer=n).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Diese Nummer ist schon an eine andere Person vergeben.")
        return n

    def clean(self):
        daten = super().clean()
        if not daten.get("fs_gesehen_am"):
            daten["fs_gesehen_von"] = ""  # die Vorbelegung zählt nur mit Datum
        return daten

    def save(self, commit=True):
        if "personalnummer" in self.fields:  # nur wenn das Feld (für Admins) da war
            self.instance.personalnummer = self.cleaned_data.get("personalnummer")
        return super().save(commit=commit)

    def abschnitte(self):
        erg = []
        for titel, felder in self.ABSCHNITTE:
            vorhanden = [self[f] for f in felder if f in self.fields]
            if vorhanden:
                erg.append((titel, vorhanden))
        return erg


class SchulungForm(forms.ModelForm):
    class Meta:
        model = Schulung
        fields = ["thema", "datum", "gueltig_bis", "bemerkung"]
        widgets = {"datum": DatumEingabe(), "gueltig_bis": DatumEingabe()}


class PersonalEinstellungenForm(forms.ModelForm):
    class Meta:
        model = PersonalEinstellungen
        fields = [
            "fs_pruefung_monate",
            "ifsg_wiederholung_monate",
            "vorlauf_tage",
            "urlaub_verfall_monat",
            "urlaub_verfall_tag",
            "stammdaten_loeschen_jahre",
            "fs_kopie_erlaubt",
        ]


class DokumentForm(forms.ModelForm):
    datei = forms.FileField(label="Datei (PDF oder Foto, höchstens 10 MB)")

    class Meta:
        model = Dokument
        fields = ["kategorie", "titel", "datum"]
        widgets = {"datum": DatumEingabe()}

    def __init__(self, *args, kategorien, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["kategorie"].queryset = kategorien


class DokumentKategorieForm(forms.ModelForm):
    class Meta:
        model = DokumentKategorie
        fields = ["name", "nur_personal"]


class StellenKontoForm(forms.Form):
    """Passwort für das Konto einer Ausgabestelle (ADR 0059)."""

    passwort1 = forms.CharField(
        label="Passwort", strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password", "autocapitalize": "none",
                                          "autocorrect": "off"}),
        help_text="Frei wählbar, ohne Passwort-Regeln (nur ohne Leerzeichen). Für diese Konten "
        "gibt es keinen Zwei-Faktor-Code – ein längeres Passwort schützt besser.",
    )  # fmt: skip
    passwort2 = forms.CharField(
        label="Passwort wiederholen", strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )  # fmt: skip

    def __init__(self, *args, neu=True, **kwargs):
        super().__init__(*args, **kwargs)
        if not neu:
            self.fields["passwort1"].label = "Neues Passwort"
        frei = self.fields["passwort1"].help_text
        passwort_regeln.anbringen(self, "passwort1", "passwort2", alle=False)
        self.fields["passwort1"].help_text = format_html(
            "{}{}", frei, self.fields["passwort1"].help_text)  # fmt: skip

    def clean_passwort1(self):
        from apps.konten.validierung import leerzeichen_pruefen

        passwort = self.cleaned_data["passwort1"]
        leerzeichen_pruefen(passwort)
        return passwort

    def clean(self):
        daten = super().clean()
        if daten.get("passwort1") and daten.get("passwort1") != daten.get("passwort2"):
            self.add_error("passwort2", "Die Passwörter stimmen nicht überein.")
        return daten
