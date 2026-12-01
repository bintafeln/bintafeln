from django import forms
from django.core.validators import RegexValidator
from django.db import models
from django.utils import timezone

from apps.adressen.models import Adresse
from apps.bank.models import BankEinstellungen, Bankkonto, Bankzugang, Kategorie
from apps.konten.forms import DatumEingabe


def _feld(feld, **angaben):
    """Adressen ohne „https://“ davor gelten als https (Vorgabe ab Django 6)."""
    if isinstance(feld, models.URLField):
        angaben["assume_scheme"] = "https"
    return feld.formfield(**angaben)


def pin_feld(pflicht: bool) -> forms.CharField:
    return forms.CharField(
        label="Online-Banking-PIN", required=pflicht, strip=False, max_length=100,
        widget=forms.PasswordInput(attrs={"autocomplete": "off"}),
        help_text="" if pflicht else "Leer lassen, um die gespeicherte PIN zu verwenden.",
    )  # fmt: skip


class ZugangForm(forms.ModelForm):
    """Angaben zur Bank; beim Anlegen und wenn sich etwas ändert, wird neu verbunden."""

    class Meta:
        model = Bankzugang
        fields = ["name", "blz", "adresse", "anmeldename", "kunde"]
        formfield_callback = _feld

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["pin"] = pin_feld(not self.instance.pin_gespeichert)

    def clean_blz(self):
        blz = self.cleaned_data["blz"].replace(" ", "")
        if not (blz.isdigit() and len(blz) == 8):
            raise forms.ValidationError("Die Bankleitzahl hat acht Ziffern.")
        return blz

    def clean_adresse(self):
        adresse = self.cleaned_data["adresse"]
        if not adresse.startswith("https://"):
            raise forms.ValidationError("Die Adresse muss mit https:// beginnen.")
        return adresse


API_ANGABE = r"^[A-Za-z0-9_.@+][A-Za-z0-9_.@+=/-]{0,199}\Z"


def _api_feld(label: str, hilfe: str) -> forms.CharField:
    return forms.CharField(
        label=label, max_length=200, strip=True, help_text=hilfe,
        widget=forms.PasswordInput(attrs={"autocomplete": "off"}),
        validators=[RegexValidator(API_ANGABE, "Bitte genau so eintragen, wie PayPal es anzeigt.")],
    )  # fmt: skip


class PaypalForm(forms.ModelForm):
    """PayPal-Zugang (ADR 0200): API-Benutzername, API-Passwort und Signatur aus PayPal. Passwort
    und Signatur werden nur an den Dienst weitergegeben, nicht in bintafeln gespeichert."""

    class Meta:
        model = Bankzugang
        fields = ["name", "anmeldename"]
        labels = {"anmeldename": "API-Benutzername"}
        help_texts = {
            "name": "Zum Wiedererkennen, z. B. „PayPal“.",
            "anmeldename": "Aus den API-Zugangsdaten von PayPal (NVP/SOAP, mit Signatur); "
            "er sieht etwa so aus: name_api1.example.org",
        }  # fmt: skip

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["anmeldename"].validators.append(
            RegexValidator(API_ANGABE, "Bitte genau so eintragen, wie PayPal ihn anzeigt.")
        )
        self.fields["api_passwort"] = _api_feld("API-Passwort", "Steht bei PayPal darunter.")
        self.fields["signatur"] = _api_feld("Signatur", "Die lange Zeichenfolge darunter.")


class PinForm(forms.Form):
    """Die PIN für einen einzelnen Auftrag."""

    def __init__(self, *args, zugang: Bankzugang, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["pin"] = pin_feld(not zugang.pin_gespeichert)


class SpeichernForm(forms.Form):
    """PIN aufbewahren und automatischer Abruf – entscheidet nur die Person selbst."""

    pin_speichern = forms.BooleanField(
        label="PIN verschlüsselt speichern", required=False,
        help_text="Dann fragt bintafeln beim Abruf nicht mehr danach. Ohne Haken geben Sie die "
        "PIN bei jedem Abruf ein.",
    )  # fmt: skip
    naechtlich = forms.BooleanField(
        label="Jede Nacht automatisch abrufen", required=False,
        help_text="Nur mit gespeicherter PIN. Verlangt die Bank eine neue Freigabe in der App, "
        "bekommen Sie eine Nachricht; bis dahin ruht der automatische Abruf.",
    )  # fmt: skip
    pin = pin_feld(False)

    def __init__(self, *args, zugang: Bankzugang, **kwargs):
        super().__init__(*args, **kwargs)
        self.zugang = zugang
        self.fields["pin"].help_text = "Nur nötig, wenn Sie die PIN neu speichern lassen."
        if zugang.paypal:  # keine PIN: der Schlüssel ist immer gespeichert
            del self.fields["pin_speichern"], self.fields["pin"]
            self.fields["naechtlich"].help_text = ""

    def clean(self):
        daten = super().clean()
        if self.zugang.paypal:
            return daten
        if daten.get("naechtlich") and not daten.get("pin_speichern"):
            self.add_error("naechtlich", "Der automatische Abruf braucht die gespeicherte PIN.")
        if daten.get("pin_speichern") and not daten.get("pin") and not self.zugang.pin_gespeichert:
            self.add_error("pin", "Bitte die PIN eintragen, die gespeichert werden soll.")
        return daten


class EinstellungenForm(forms.ModelForm):
    class Meta:
        model = BankEinstellungen
        fields = ["tage_zurueck", "nachts_um", "nur_eingaenge", "eindeutige_automatisch",
                  "aufbewahren_monate", "glaeubiger_id"]  # fmt: skip

    def clean_glaeubiger_id(self):
        from apps.bank.lastschriften import glaeubiger_id_gueltig

        wert = "".join(self.cleaned_data["glaeubiger_id"].split()).upper()
        if wert and not glaeubiger_id_gueltig(wert):
            raise forms.ValidationError(
                "Diese Gläubiger-ID stimmt nicht (Form DE98ZZZ09999999999, Prüfziffer). "
                "Bitte prüfen."
            )
        return wert

    def clean_tage_zurueck(self):
        tage = self.cleaned_data["tage_zurueck"]
        if not 1 <= tage <= 90:
            raise forms.ValidationError("Bitte 1 bis 90 Tage.")
        return tage

    def clean_nachts_um(self):
        stunde = self.cleaned_data["nachts_um"]
        if stunde > 23:
            raise forms.ValidationError("Bitte eine Stunde von 0 bis 23.")
        return stunde


class KategorieForm(forms.ModelForm):
    class Meta:
        model = Kategorie
        fields = ["name", "reihenfolge", "aktiv", "personen"]

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        andere = Kategorie.objects.filter(name__iexact=name).exclude(pk=self.instance.pk)
        if andere.exists():
            raise forms.ValidationError("Diese Kategorie gibt es schon.")
        return name


class KontostandForm(forms.ModelForm):
    """Kontostand von Hand, wenn die Bank keinen liefert."""

    class Meta:
        model = Bankkonto
        fields = ["stand_von_hand", "stand_von_hand_am"]
        localized_fields = ["stand_von_hand"]
        widgets = {"stand_von_hand_am": DatumEingabe()}

    def clean(self):
        daten = super().clean()
        stand, am = daten.get("stand_von_hand"), daten.get("stand_von_hand_am")
        if (stand is None) != (am is None):
            raise forms.ValidationError("Bitte Kontostand und Tag zusammen angeben (oder beide "
                                        "leeren).")  # fmt: skip
        if am and am > timezone.localdate():
            raise forms.ValidationError("Der Tag liegt in der Zukunft.")
        return daten


class NeueAdresseForm(forms.ModelForm):
    """Neuer Spender aus einem Umsatz: nur das Nötigste, der Rest im Adressbuch."""

    class Meta:
        model = Adresse
        fields = ["art", "organisation", "vorname", "nachname", "strasse", "plz", "ort"]

    def clean(self):
        daten = super().clean()
        if not (daten.get("organisation") or daten.get("nachname")):
            raise forms.ValidationError("Bitte einen Namen eintragen (Organisation oder Nachname).")
        return daten
