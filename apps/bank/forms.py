from django import forms
from django.db import models

from apps.adressen.models import Adresse
from apps.bank.models import BankEinstellungen, Bankzugang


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

    def clean(self):
        daten = super().clean()
        if daten.get("naechtlich") and not daten.get("pin_speichern"):
            self.add_error("naechtlich", "Der automatische Abruf braucht die gespeicherte PIN.")
        if daten.get("pin_speichern") and not daten.get("pin") and not self.zugang.pin_gespeichert:
            self.add_error("pin", "Bitte die PIN eintragen, die gespeichert werden soll.")
        return daten


class EinstellungenForm(forms.ModelForm):
    class Meta:
        model = BankEinstellungen
        fields = ["tage_zurueck", "nachts_um", "nur_eingaenge", "aufbewahren_monate"]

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
