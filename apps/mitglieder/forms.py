from django import forms
from django.contrib.auth import get_user_model

from apps.adressen.models import Adresse
from apps.core.auswahl import (
    AUSTRITTSGRUENDE,
    MITGLIEDSARTEN,
    ZAHLUNGSARTEN,
    ZAHLWEISEN,
    mit_vorhandenem,
)
from apps.konten.forms import DatumEingabe
from apps.mitglieder.models import Mitglied, MitgliederEinstellungen, Tagesordnungspunkt


def _auswahl(liste, wert, leer=True):
    return mit_vorhandenem(([("", "—")] if leer else []) + [(w, w) for w in liste], wert)


class MitgliedForm(forms.ModelForm):
    adresse = forms.ModelChoiceField(
        label="Adresse (aus dem Adressbuch)", queryset=Adresse.objects.none(),
        help_text="Nicht dabei? Oben „Neue Adresse anlegen“ – dort lässt sich die Mitgliedschaft "
        "gleich mit eintragen.",
    )  # fmt: skip
    art = forms.ChoiceField(label="Art der Mitgliedschaft")
    zahlweise = forms.ChoiceField(label="Zahlweise", required=False)
    zahlungsart = forms.ChoiceField(label="Zahlungsart", required=False)
    austrittsgrund = forms.ChoiceField(label="Grund des Austritts", required=False)
    benutzer = forms.ModelChoiceField(
        label="Zugleich Mitarbeiter/in (Konto)", required=False,
        queryset=get_user_model().objects.none(),
    )  # fmt: skip

    ABSCHNITTE = [
        ("Mitgliedschaft", ["adresse", "nummer", "art", "eintritt", "benutzer"]),
        ("Beitrag", ["jahresbeitrag", "zahlweise", "zahlungsart"]),
        ("Austritt und Notiz", ["austritt", "austrittsgrund", "notiz"]),
    ]

    class Meta:
        model = Mitglied
        fields = ["adresse", "nummer", "art", "eintritt", "benutzer", "jahresbeitrag",
                  "zahlweise", "zahlungsart", "austritt", "austrittsgrund", "notiz"]  # fmt: skip
        widgets = {"eintritt": DatumEingabe(), "austritt": DatumEingabe(),
                   "notiz": forms.Textarea(attrs={"rows": 3})}  # fmt: skip
        localized_fields = ["jahresbeitrag"]
        help_texts = {"nummer": "Wird beim Anlegen fortlaufend vorgeschlagen."}

    def __init__(self, *args, ohne_adresse=False, **kwargs):
        super().__init__(*args, **kwargs)
        m = self.instance
        if ohne_adresse:  # eingebettet in „Adresse bearbeiten“: die Adresse steht schon fest
            del self.fields["adresse"]
        if "adresse" in self.fields:
            frei = Adresse.objects.filter(mitglied__isnull=True)
            if m.pk:
                frei = frei | Adresse.objects.filter(pk=m.adresse_id)
            self.fields["adresse"].queryset = frei.order_by("organisation", "nachname")
        self.fields["art"].choices = _auswahl(MITGLIEDSARTEN, m.art, leer=False)
        self.fields["zahlweise"].choices = _auswahl(ZAHLWEISEN, m.zahlweise)
        self.fields["zahlungsart"].choices = _auswahl(ZAHLUNGSARTEN, m.zahlungsart)
        self.fields["austrittsgrund"].choices = _auswahl(AUSTRITTSGRUENDE, m.austrittsgrund)
        konten = get_user_model().objects.filter(mitglied__isnull=True)
        if m.benutzer_id:
            konten = konten | get_user_model().objects.filter(pk=m.benutzer_id)
        self.fields["benutzer"].queryset = konten.order_by("last_name", "first_name", "username")
        self.fields["benutzer"].label_from_instance = lambda b: b.get_full_name() or b.username
        if not MitgliederEinstellungen.mit_beitraegen():
            for name in ("jahresbeitrag", "zahlweise", "zahlungsart"):
                del self.fields[name]

    def clean(self):
        daten = super().clean()
        if daten.get("austritt") and not daten.get("austrittsgrund"):
            self.add_error("austrittsgrund", "Bitte den Grund des Austritts wählen.")
        return daten

    def abschnitte(self):
        abschnitte = [(t, [self[n] for n in namen if n in self.fields])
                      for t, namen in self.ABSCHNITTE]  # fmt: skip
        return [(t, felder) for t, felder in abschnitte if felder]  # z. B. ohne Beiträge


class AdressnummerForm(forms.ModelForm):
    """Nächste Adressnummer für alle Adressen ohne Mitgliedschaft (ADR 0133)."""

    class Meta:
        from apps.adressen.models import AdressEinstellungen

        model = AdressEinstellungen
        fields = ["naechste_nummer"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["naechste_nummer"].required = False

    def clean_naechste_nummer(self):
        # leer gelassen: die bisherige Nummer bleiben
        return self.cleaned_data["naechste_nummer"] or self.instance.naechste_nummer


class MitgliederEinstellungenForm(forms.ModelForm):
    class Meta:
        model = MitgliederEinstellungen
        fields = ["beitraege", "standard_beitrag", "anteilig", "naechste_nummer",
                  "versammlung_max_mb"]  # fmt: skip
        localized_fields = ["standard_beitrag"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.beitraege:  # erscheinen nach dem Einschalten und Speichern
            del self.fields["standard_beitrag"], self.fields["anteilig"]
        # Fehlt die Angabe (Formular ohne dieses Feld), bleibt der bisherige Wert
        self.fields["versammlung_max_mb"].required = False

    def clean_versammlung_max_mb(self):
        wert = self.cleaned_data.get("versammlung_max_mb")
        return self.instance.versammlung_max_mb if wert is None else wert


class TagesordnungspunktForm(forms.ModelForm):
    class Meta:
        model = Tagesordnungspunkt
        fields = ["titel", "unterpunkte"]
        widgets = {"unterpunkte": forms.Textarea(attrs={"rows": 5})}


class PunktLinkForm(forms.Form):
    """Ein Link an einem Tagesordnungspunkt (z. B. ein Video in der eigenen Ablage)."""

    titel = forms.CharField(label="Titel", max_length=200)
    link = forms.URLField(label="Link", max_length=500, assume_scheme="https")

    def clean_link(self):
        link = self.cleaned_data["link"]
        if not link.lower().startswith(("https://", "http://")):
            raise forms.ValidationError("Bitte eine Adresse eintragen, die mit https:// beginnt.")
        return link
