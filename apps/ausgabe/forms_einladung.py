"""Formular „Kunden einladen“ (ADR 0280)."""

from django import forms
from django.utils import timezone

from apps.ausgabe import einladung
from apps.ausgabe.models import Einladung
from apps.core.forms import Mehrfachauswahl
from apps.konten.forms import DatumEingabe
from apps.kunden.models import Ausgabestelle


class EinladungForm(forms.ModelForm):
    gruppen = forms.MultipleChoiceField(
        label="Wer bekommt die Einladung?", widget=forms.CheckboxSelectMultiple,
        error_messages={"required": "Bitte mindestens eine Gruppe anhaken."},
    )  # fmt: skip
    stellen = forms.ModelMultipleChoiceField(
        label="Aktive Kunden nur von diesen Ausgabestellen", required=False,
        queryset=Ausgabestelle.objects.filter(aktiv=True).order_by("name"),
        widget=Mehrfachauswahl(leer="alle Ausgabestellen"),
    )  # fmt: skip

    class Meta:
        model = Einladung
        fields = ["produkt", "datum", "uhrzeit", "ausgabestelle", "zusatz", "mit_ausweis",
                  "je_stunde"]  # fmt: skip
        widgets = {
            "datum": DatumEingabe(),
            "uhrzeit": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
            "zusatz": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        zahl = einladung.anzahlen()
        self.fields["gruppen"].choices = [
            (k, f"{name} – {zahl[k]} mit E-Mail-Adresse") for k, name in einladung.gruppen()
        ]
        self.fields["gruppen"].initial = [einladung.AKTIV]
        self.fields["ausgabestelle"].queryset = Ausgabestelle.objects.filter(aktiv=True).order_by(
            "name"
        )
        self.fields["ausgabestelle"].empty_label = "– kein Ort in der Mail –"

    def clean_datum(self):
        datum = self.cleaned_data["datum"]
        if datum < timezone.localdate():
            raise forms.ValidationError("Der Tag liegt in der Vergangenheit.")
        return datum
