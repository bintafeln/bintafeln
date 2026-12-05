from django import forms

from apps.gebaeude.models import GebaeudeEinstellungen, Geraet


class GeraetForm(forms.ModelForm):
    class Meta:
        model = Geraet
        fields = ["name", "art", "raum", "anzeigen", "schaltbar", "schalterseite", "bildschirm",
                  "reihenfolge"]  # fmt: skip

    def __init__(self, *args, monitore=(), **kwargs):
        super().__init__(*args, **kwargs)
        # Monitore aus den Modulen (ADR 0230); ein gespeicherter, der fehlt, bleibt wählbar
        wahl = [("", "– keiner –"), *monitore]
        gespeichert = self.instance.bildschirm
        if gespeichert and gespeichert not in dict(wahl):
            wahl.append((gespeichert, "(nicht mehr vorhanden)"))
        self.fields["bildschirm"] = forms.ChoiceField(
            label="Vorschau", required=False, choices=wahl,
            help_text=Geraet._meta.get_field("bildschirm").help_text)  # fmt: skip

    def clean(self):
        daten = super().clean()
        schaltbare = (Geraet.Art.HEIZUNG, Geraet.Art.LICHT, Geraet.Art.TASTE)
        if daten.get("schaltbar") and daten.get("art") not in schaltbare:
            self.add_error("schaltbar", "Schalten lassen sich nur Heizungen, Licht oder "
                           "Schalter und Tasten.")  # fmt: skip
        if (daten.get("bildschirm")
                and daten.get("schalterseite") != Geraet.Schalterseite.SCHALTER):  # fmt: skip
            self.add_error("bildschirm", "Eine Vorschau gibt es nur bei Schaltern auf der Seite "
                           "„Kundenmonitore“.")  # fmt: skip
        seite, art = daten.get("schalterseite"), daten.get("art")
        tastenseiten = (Geraet.Schalterseite.HEIZUNG, Geraet.Schalterseite.SCHRANKE)
        if seite and art == Geraet.Art.TASTE and seite not in tastenseiten:
            self.add_error("schalterseite", "Tasten stehen auf der Seite „Heizung“ oder – wie "
                           "der Schrankenöffner – auf „Schranke“.")  # fmt: skip
        elif seite == Geraet.Schalterseite.SCHRANKE and art != Geraet.Art.TASTE:
            self.add_error("schalterseite", "Auf die Seite „Schranke“ kommen nur Tasten (Art "
                           "„Taste“).")  # fmt: skip
        elif seite == Geraet.Schalterseite.HEIZUNG and art == Geraet.Art.HEIZUNG:
            pass  # Heizungen stehen dort ohnehin – kein Fehler, sonst speichert die Seite nichts
        elif seite and art not in (Geraet.Art.LICHT, Geraet.Art.TASTE):
            self.add_error("schalterseite", "Auf eine weitere Seite kommen nur Schalter (Art "
                           "„Licht oder Schalter“) und Tasten.")  # fmt: skip
        return daten


class _GeraetFormSet(forms.BaseModelFormSet):
    def __init__(self, *args, **kwargs):
        from apps.core import module

        self.monitore = [(b.kennung, b.titel) for b in module.bildschirme()]  # einmal je Seite
        super().__init__(*args, **kwargs)

    def get_form_kwargs(self, index):
        return {**super().get_form_kwargs(index), "monitore": self.monitore}


GeraetFormSet = forms.modelformset_factory(Geraet, form=GeraetForm, formset=_GeraetFormSet,
                                           extra=0)  # fmt: skip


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


class EnergieForm(forms.ModelForm):
    """Welcher gemeldete Sensor welcher Wert des Stromzählers ist (Seite „Energie“, ADR 0232).
    Zur Wahl stehen nur Sensoren mit passender Einheit."""

    ENERGIE = ("Wh", "kWh", "MWh")
    LEISTUNG = ("W", "kW", "MW")

    class Meta:
        model = GebaeudeEinstellungen
        fields = [*GebaeudeEinstellungen.ENERGIE_FELDER, *GebaeudeEinstellungen.LEISTUNG_FELDER]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        sensoren = list(Geraet.objects.filter(kennung__startswith="sensor.").order_by("name"))
        for feld in self.fields:
            einheiten = self.ENERGIE if feld.startswith("energie") else self.LEISTUNG
            passend = [g.pk for g in sensoren
                       if str((g.werte or {}).get("einheit") or "") in einheiten]  # fmt: skip
            gewaehlt = getattr(self.instance, f"{feld}_id")  # bleibt wählbar, auch ohne Einheit
            self.fields[feld].queryset = Geraet.objects.filter(
                pk__in=[*passend, *([gewaehlt] if gewaehlt else [])]
            ).order_by("name")
            self.fields[feld].label_from_instance = lambda g: (
                f"{g.name} ({g.kennung}, {g.zustand} {(g.werte or {}).get('einheit', '')})"
            )
            self.fields[feld].empty_label = "– nicht zugeordnet –"

    def clean(self):
        daten = super().clean()
        gewaehlt = [g for g in daten.values() if g]
        if len(gewaehlt) != len(set(gewaehlt)):
            raise forms.ValidationError("Jeder Sensor kann nur einen Wert haben.")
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
