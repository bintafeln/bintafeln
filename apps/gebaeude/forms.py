from django import forms

from apps.gebaeude.models import GebaeudeEinstellungen, Geraet


class GeraetForm(forms.ModelForm):
    class Meta:
        model = Geraet
        fields = ["name", "art", "raum", "anzeigen", "schaltbar", "zur_heizung", "reihenfolge"]

    def clean(self):
        daten = super().clean()
        schaltbare = (Geraet.Art.HEIZUNG, Geraet.Art.LICHT, Geraet.Art.TASTE)
        if daten.get("schaltbar") and daten.get("art") not in schaltbare:
            self.add_error("schaltbar", "Schalten lassen sich nur Heizungen, Licht oder "
                           "Schalter und Tasten.")  # fmt: skip
        if daten.get("zur_heizung") and daten.get("art") != Geraet.Art.LICHT:
            self.add_error("zur_heizung", "Auf die Seite „Heizung“ kommen zusätzlich nur "
                           "Schalter (Art „Licht oder Schalter“); Heizungen stehen dort "
                           "ohnehin.")  # fmt: skip
        return daten


GeraetFormSet = forms.modelformset_factory(Geraet, form=GeraetForm, extra=0)


class TuerfreigabeForm(forms.ModelForm):
    """Welches gemeldete Gerät welche Aufgabe der Türfreigabe hat (ADR 0214). Je Aufgabe stehen
    nur Geräte aus dem passenden Bereich von Home Assistant zur Wahl."""

    class Meta:
        model = GebaeudeEinstellungen
        fields = list(GebaeudeEinstellungen.TUER_FELDER)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for feld, bereich in GebaeudeEinstellungen.TUER_FELDER.items():
            self.fields[feld].queryset = Geraet.objects.filter(
                kennung__startswith=f"{bereich}."
            ).order_by("kennung")
            self.fields[feld].label_from_instance = lambda g: f"{g.name} ({g.kennung})"
            self.fields[feld].empty_label = "– nicht zugeordnet –"

    def clean(self):
        daten = super().clean()
        gewaehlt = [g for g in daten.values() if g]
        if len(gewaehlt) != len(set(gewaehlt)):
            raise forms.ValidationError("Jedes Gerät kann nur eine Aufgabe haben.")
        return daten


class BatterieWarnungForm(forms.ModelForm):
    """Grenze und Erinnerung der Batteriewarnung (ADR 0219)."""

    class Meta:
        model = GebaeudeEinstellungen
        fields = ["warnen_unter", "erinnern_nach"]


class HeizungVorgabenForm(forms.ModelForm):
    """Feste Temperaturen zum Antippen auf der Seite „Heizung“ (ADR 0229)."""

    class Meta:
        model = GebaeudeEinstellungen
        fields = ["heizung_vorgaben"]

    def clean_heizung_vorgaben(self):
        from apps.gebaeude import ablauf

        text = self.cleaned_data["heizung_vorgaben"]
        try:
            ablauf.vorgaben_lesen(text)
        except ablauf.GebaeudeFehler as fehler:
            raise forms.ValidationError(str(fehler)) from None
        return text
