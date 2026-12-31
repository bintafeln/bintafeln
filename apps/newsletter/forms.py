from django import forms

from apps.antraege import sprachen
from apps.core.forms import Mehrfachauswahl
from apps.newsletter.models import GRUPPEN, Empfaenger, Rundbrief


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


class RundbriefForm(forms.ModelForm):
    """Betreff und Text eines Newsletters; der Text im Editor (static/js/html_editor.js),
    gespeichert als bereinigtes HTML."""

    gruppen = forms.MultipleChoiceField(
        label="An diese Gruppen", choices=GRUPPEN, required=False,
        widget=forms.CheckboxSelectMultiple,
        help_text="Nichts angehakt = alle angemeldeten Adressen der Liste.",
    )  # fmt: skip

    einzelne = forms.ModelMultipleChoiceField(
        label="Nur an einzelne Empfänger", required=False, queryset=Empfaenger.objects.none(),
        widget=Mehrfachauswahl(leer="niemand einzeln – es gelten die Gruppen", suche_ab=2),
        help_text="Zum Suchen aufklappen und Name oder E-Mail-Adresse tippen. Sind hier Personen "
                  "angehakt, geht der Newsletter nur an sie; die Gruppen zählen dann nicht.",
    )  # fmt: skip

    class Meta:
        model = Rundbrief
        fields = ["betreff", "text", "gruppen", "einzelne", "je_stunde"]
        widgets = {
            "text": forms.Textarea(attrs={"rows": 16, "class": "html-eingabe", "data-editor": ""}),
        }

    def __init__(self, *args, grafiken: bool = False, einzeln: bool = False, **kwargs):
        super().__init__(*args, **kwargs)
        if einzeln:  # zeigt Adressen: nur mit dem Recht für die Empfängerliste
            feld = self.fields["einzelne"]
            feld.queryset = Empfaenger.objects.filter(stand=Empfaenger.Stand.ANGEMELDET).order_by(
                "name", "email"
            )
            feld.label_from_instance = lambda e: f"{e.name} · {e.email}" if e.name else e.email
        else:  # ohne das Recht bleibt eine vorhandene Auswahl, wie sie ist
            del self.fields["einzelne"]
        if grafiken:  # Knopf „Grafik“ im Editor: die Grafiken der Serienbriefe (ADR 0138)
            from django.urls import reverse

            self.fields["text"].widget.attrs["data-editor-grafiken"] = reverse(
                "serienbriefe:grafiken"
            )
        self.fields["text"].widget.attrs["data-editor-ohne"] = "bild"

    def clean_text(self):
        from apps.serienbriefe import gestaltung

        text = gestaltung.speichern(self.cleaned_data["text"])
        if not gestaltung.mail_text(text).strip():
            raise forms.ValidationError("Bitte einen Text schreiben.")
        return text


class AnmeldenForm(forms.Form):
    """Öffentliche Seite „Newsletter bestellen“."""

    email = forms.EmailField(label="Ihre E-Mail-Adresse", max_length=254)
    name = forms.CharField(label="Ihr Name (freiwillig)", max_length=150, required=False)
    # Falle für Programme, die jedes Feld ausfüllen; Menschen sehen das Feld nicht
    website = forms.CharField(required=False)
