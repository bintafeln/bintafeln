from django import forms

from apps.anrufbeantworter.models import AnrufbeantworterEinstellungen


class EinstellungenForm(forms.ModelForm):
    class Meta:
        model = AnrufbeantworterEinstellungen
        fields = ["aufbewahrung_tage"]
        widgets = {"aufbewahrung_tage": forms.NumberInput(attrs={"min": 1, "max": 3650})}

    def clean_aufbewahrung_tage(self):
        tage = self.cleaned_data["aufbewahrung_tage"]
        if not 1 <= tage <= 3650:
            raise forms.ValidationError("Bitte zwischen 1 und 3650 Tagen.")
        return tage
