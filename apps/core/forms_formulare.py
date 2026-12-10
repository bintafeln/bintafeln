"""Formular zum Hochladen eigener Formulare (ADR 0268)."""

from django import forms
from django.contrib.auth.models import Group

from apps.core import formulare
from apps.core.forms import Mehrfachauswahl
from apps.core.models import FormularDatei


class FormularDateiForm(forms.ModelForm):
    hochladen = forms.FileField(
        label="Datei", required=False,
        help_text=f"PDF, Word, Excel, OpenOffice oder ein Bild (JPG, PNG), höchstens "
        f"{formulare.MAX_MB} MB.",
    )  # fmt: skip

    ABSCHNITTE = [
        ("Formular", ["titel", "beschreibung", "gruppe"]),
        ("Datei und wer sie bekommt", ["hochladen", "rollen"]),
    ]

    class Meta:
        model = FormularDatei
        fields = ["titel", "beschreibung", "gruppe", "rollen"]
        widgets = {"rollen": Mehrfachauswahl(leer="alle, die Formulare ausdrucken dürfen")}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["rollen"].queryset = Group.objects.order_by("name")
        self.fields["gruppe"].widget.attrs["list"] = "formular-ueberschriften"
        self.fields["hochladen"].widget.attrs["accept"] = ",".join(
            f".{e}" for e in formulare.ENDUNGEN
        )
        if self.instance.pk:
            self.fields["hochladen"].label = "Neue Fassung hochladen"
            self.fields["hochladen"].help_text = (
                f"Ersetzt „{self.instance.dateiname}“. " + self.fields["hochladen"].help_text
            )

    def clean_hochladen(self):
        datei = self.cleaned_data.get("hochladen")
        if not datei:
            if not self.instance.pk:
                raise forms.ValidationError("Bitte eine Datei wählen.")
            return None
        if formulare.endung(datei.name) not in formulare.ENDUNGEN:
            raise forms.ValidationError(
                "Diese Art von Datei geht nicht. Bitte PDF, Word, Excel, OpenOffice, JPG oder PNG."
            )
        if datei.size > formulare.MAX_MB * 1024 * 1024:
            raise forms.ValidationError(
                f"Die Datei darf höchstens {formulare.MAX_MB} MB groß sein."
            )
        return datei

    def abschnitte(self):
        return [(t, [self[n] for n in namen]) for t, namen in self.ABSCHNITTE]
