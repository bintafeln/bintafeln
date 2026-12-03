from django import forms

from apps.gebaeude.models import GebaeudeEinstellungen, Geraet


class GeraetForm(forms.ModelForm):
    class Meta:
        model = Geraet
        fields = ["name", "art", "raum", "anzeigen", "schaltbar", "reihenfolge"]

    def clean(self):
        daten = super().clean()
        schaltbare = (Geraet.Art.HEIZUNG, Geraet.Art.LICHT, Geraet.Art.TASTE)
        if daten.get("schaltbar") and daten.get("art") not in schaltbare:
            self.add_error("schaltbar", "Schalten lassen sich nur Heizungen, Licht oder "
                           "Schalter und Tasten.")  # fmt: skip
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
