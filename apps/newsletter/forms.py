from django import forms

from apps.antraege import sprachen
from apps.newsletter.models import GRUPPEN, Empfaenger


class EmpfaengerForm(forms.ModelForm):
    class Meta:
        model = Empfaenger
        fields = ["email", "name", *(g for g, _ in GRUPPEN), "sprache"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        wahl = [("", "– nur Deutsch –")]
        wahl += [(s.code, s.deutsch) for s in sprachen.SPRACHEN if s.code != "de"]
        # ein gespeicherter Wert, der nicht mehr in der Liste steht, bleibt wählbar
        aktuell = self.instance.sprache
        if aktuell and aktuell not in dict(wahl):
            wahl.append((aktuell, aktuell))
        self.fields["sprache"] = forms.ChoiceField(
            label="Zweite Sprache", choices=wahl, required=False,
            help_text=Empfaenger._meta.get_field("sprache").help_text,
        )  # fmt: skip

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if Empfaenger.objects.filter(email=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Diese E-Mail-Adresse steht schon in der Liste.")
        return email
