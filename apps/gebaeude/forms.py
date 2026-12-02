from django import forms

from apps.gebaeude.models import Geraet


class GeraetForm(forms.ModelForm):
    class Meta:
        model = Geraet
        fields = ["name", "art", "raum", "anzeigen", "schaltbar", "reihenfolge"]

    def clean(self):
        daten = super().clean()
        if daten.get("schaltbar") and daten.get("art") not in (Geraet.Art.HEIZUNG,
                                                               Geraet.Art.LICHT):  # fmt: skip
            self.add_error("schaltbar", "Schalten lassen sich nur Heizungen und Licht oder "
                           "Schalter.")  # fmt: skip
        return daten


GeraetFormSet = forms.modelformset_factory(Geraet, form=GeraetForm, extra=0)
