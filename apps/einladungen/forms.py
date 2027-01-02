import json
import re

from django import forms
from django.utils import timezone

from apps.core.forms import Mehrfachauswahl
from apps.einladungen import gaeste, versand
from apps.einladungen.models import Einladung, Gast
from apps.konten import rollen
from apps.konten.forms import DatumEingabe

ZEIT = {"type": "time"}
# passt zu „Sie“ und zu „Du“
TEXT = ("<p>{anrede}</p><p>herzliche Einladung: {anlass}.</p><p>Wir freuen uns auf viele Gäste "
        "und auf eine Antwort bis zum {antwort_bis}.</p>"
        "<p>Mit freundlichen Grüßen<br>{tafel}</p>")  # fmt: skip


class EinladungForm(forms.ModelForm):
    """Angaben und Text; der Text im Editor (static/js/html_editor.js) als bereinigtes HTML."""

    class Meta:
        model = Einladung
        fields = ["anlass", "datum", "beginn", "ende", "ort", "antwort_bis", "begleitung_max",
                  "ansprache", "betreff", "text", "am_monitor", "je_stunde",
                  "loeschen_nach_tagen"]  # fmt: skip
        widgets = {
            "datum": DatumEingabe(), "antwort_bis": DatumEingabe(),
            "beginn": forms.TimeInput(attrs=ZEIT, format="%H:%M"),
            "ende": forms.TimeInput(attrs=ZEIT, format="%H:%M"),
            "text": forms.Textarea(attrs={"rows": 14, "class": "html-eingabe", "data-editor": ""}),
        }  # fmt: skip

    def __init__(self, *args, grafiken: bool = False, **kwargs):
        from apps.core import module

        super().__init__(*args, **kwargs)
        # Das Feld liegt versteckt hinter dem Editor: „required“ ließe den Knopf stumm stehen
        self.fields["text"].widget.use_required_attribute = lambda initial: False
        attrs = self.fields["text"].widget.attrs
        attrs["data-platzhalter"] = json.dumps({k: name for k, name, _ in versand.PLATZHALTER})
        attrs["data-editor-ohne"] = "bild"
        if grafiken:  # Knopf „Grafik“: die Grafiken der Serienbriefe (ADR 0138)
            from django.urls import reverse

            attrs["data-editor-grafiken"] = reverse("serienbriefe:grafiken")
        if not module.aktiv("aushang"):
            del self.fields["am_monitor"]
        if not self.instance.pk and not self.is_bound:
            self.initial |= {"betreff": "Einladung: {anlass}", "text": TEXT}

    def _platzhalter(self, text: str) -> str:
        bekannt = {k for k, _, _ in versand.PLATZHALTER}
        falsch = sorted(set(re.findall(r"\{(\w+)\}", text)) - bekannt)
        if falsch:
            raise forms.ValidationError(
                "Diesen Platzhalter gibt es hier nicht: " + ", ".join(f"{{{f}}}" for f in falsch)
            )
        return text

    def clean_betreff(self):
        return self._platzhalter(self.cleaned_data["betreff"])

    def clean_text(self):
        from apps.serienbriefe import gestaltung

        text = gestaltung.speichern(self.cleaned_data["text"])
        if not gestaltung.mail_text(text).strip():
            raise forms.ValidationError("Bitte einen Text schreiben.")
        return self._platzhalter(text)

    def clean(self):
        d = super().clean()
        tag, bis = d.get("datum"), d.get("antwort_bis")
        if tag and "datum" in self.changed_data and tag < timezone.localdate():
            self.add_error("datum", "Dieser Tag ist schon vorbei.")
        if tag and bis and bis > tag:
            self.add_error("antwort_bis", "Der letzte Tag für die Antwort liegt nach der "
                                          "Veranstaltung.")  # fmt: skip
        if d.get("ende") and not d.get("beginn"):
            self.add_error("beginn", "Bitte auch den Beginn eintragen.")
        return d


class GaesteForm(forms.Form):
    """Gäste dazunehmen: Gruppen wie beim Serienbrief, einzelne Adressen, von Hand."""

    gruppen = forms.MultipleChoiceField(
        label="Gruppen", required=False, widget=Mehrfachauswahl(leer="– keine Gruppe –"),
        help_text="Mehrere Haken ergeben eine gemeinsame Liste; jeder steht nur einmal darin.",
    )  # fmt: skip
    jahr = forms.TypedChoiceField(label="Spender des Jahres", coerce=int, required=False)
    kundengruppen = forms.ModelMultipleChoiceField(
        label="Kundengruppen", required=False, queryset=None,
        widget=Mehrfachauswahl(leer="alle Kundengruppen"),
    )  # fmt: skip
    nur_einwilligung = forms.BooleanField(
        label="Nur mit Einwilligung für E-Mail", required=False,
        help_text="Gilt für Adresskategorien, Spender und einzeln Gewählte.",
    )  # fmt: skip
    einzelne = forms.ModelMultipleChoiceField(
        label="Einzelne aus dem Adressbuch", required=False, queryset=None,
        widget=forms.MultipleHiddenInput,
    )  # fmt: skip
    weitere = forms.CharField(
        label="Weitere Gäste von Hand", required=False, max_length=50_000,
        widget=forms.Textarea(attrs={"rows": 5,
                                     "placeholder": "Erika Beispiel; erika@example.org"}),
        help_text="Je Zeile ein Gast: „Name; E-Mail“. Ohne E-Mail-Adresse steht der Gast nur auf "
                  "der Liste, und Sie tragen seine Antwort selbst ein.",
    )  # fmt: skip

    def __init__(self, *args, benutzer, **kwargs):
        from apps.adressen.models import Adresse
        from apps.kunden.models import Kundengruppe

        super().__init__(*args, **kwargs)
        mit_kunden = rollen.hat_recht(benutzer, gaeste.RECHT_KUNDEN)
        self.fields["gruppen"].choices = gaeste.wahl(mit_kunden)
        heute = timezone.localdate().year
        self.fields["jahr"].choices = [(j, j) for j in range(heute, heute - 6, -1)]
        self.fields["jahr"].initial = heute
        if mit_kunden:
            self.fields["kundengruppen"].queryset = Kundengruppe.objects.all()
        else:
            del self.fields["kundengruppen"]
        if rollen.hat_recht(benutzer, "adressen.sehen"):
            self.fields["einzelne"].queryset = Adresse.objects.all()
        else:
            del self.fields["einzelne"]

    def clean_weitere(self):
        gelesen, falsch = gaeste.zeilen_lesen(self.cleaned_data["weitere"])
        if falsch:
            raise forms.ValidationError("Diese Zeilen sind nicht lesbar: " + " · ".join(falsch[:5]))
        return gelesen

    def clean(self):
        d = super().clean()
        if not self.errors and not (d.get("gruppen") or d.get("einzelne") or d.get("weitere")):
            raise forms.ValidationError("Bitte eine Gruppe anhaken, jemanden suchen oder unten "
                                        "eintragen.")  # fmt: skip
        return d


class GastForm(forms.ModelForm):
    """Ein Gast: Name und E-Mail berichtigen, Antwort von Hand eintragen."""

    class Meta:
        model = Gast
        fields = ["name", "email", "antwort", "begleitung", "nachricht"]
        help_texts = {
            "antwort": "Zum Beispiel nach einem Anruf. Der Gast kann seine Antwort über den Link "
                       "weiter ändern, bis die Frist vorbei ist.",
            "begleitung": "Zählt nur bei einer Zusage.",
        }  # fmt: skip


class AntwortForm(forms.Form):
    """Öffentliche Seite hinter dem Link in der Mail."""

    antwort = forms.ChoiceField(choices=[("ja", "Ich komme"), ("nein", "Ich komme nicht")])
    begleitung = forms.TypedChoiceField(label="Ich bringe mit", coerce=int, required=False,
                                        empty_value=0)  # fmt: skip
    nachricht = forms.CharField(
        label="Nachricht an uns (freiwillig)", max_length=500, required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )  # fmt: skip

    def __init__(self, *args, hoechstens: int, **kwargs):
        super().__init__(*args, **kwargs)
        if hoechstens:
            self.fields["begleitung"].choices = [(0, "niemanden")] + [
                (n, f"{n} Person{'' if n == 1 else 'en'}") for n in range(1, hoechstens + 1)
            ]
        else:
            del self.fields["begleitung"]
