from decimal import Decimal

from django import forms

from apps.gebaeude.models import GebaeudeEinstellungen, Geraet, Vorheizen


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


class VorheizenEinstellungenForm(forms.ModelForm):
    """Außenfühler und Vorlauf für „Räume heizen“ (ADR 0252)."""

    class Meta:
        model = GebaeudeEinstellungen
        fields = ["komfort_grad", "absenk_grad", "vorheizen_raeume", "aussen_fuehler",
                  "vorlauf_kalt", "grenze_mild", "vorlauf_mild", "grenze_warm",
                  "vorlauf_warm"]  # fmt: skip

    vorheizen_raeume = forms.MultipleChoiceField(
        label="Räume mit Knopf „Jetzt heizen“", required=False,
        widget=forms.CheckboxSelectMultiple,
        help_text="Diese Räume bekommen einen Knopf auf der Seite „Räume heizen“. Ohne "
        "Häkchen stehen dort alle Räume mit freigegebenen Heizkörpern oder einer Komfortschaltung. "
        "Ein Gerät ohne eingetragenen Raum steht hier unter seinem eigenen Namen.",
    )  # fmt: skip

    def __init__(self, *args, **kwargs):
        from apps.gebaeude import vorheizen

        super().__init__(*args, **kwargs)
        gewaehlt = vorheizen.gewaehlte_raeume(self.instance)
        # ein gewählter Raum bleibt wählbar, auch wenn gerade kein Heizkörper dort freigegeben ist
        namen = sorted({*vorheizen.raumnamen(), *gewaehlt}, key=str.lower)
        self.fields["vorheizen_raeume"].choices = [(n, n) for n in namen]
        self.initial["vorheizen_raeume"] = gewaehlt
        sensoren = Geraet.objects.filter(kennung__startswith="sensor.").order_by("name")
        passend = [g.pk for g in sensoren if str((g.werte or {}).get("einheit") or "") == "°C"]
        gewaehlt = self.instance.aussen_fuehler_id  # bleibt wählbar, auch ohne Einheit
        feld = self.fields["aussen_fuehler"]
        feld.queryset = Geraet.objects.filter(
            pk__in=[*passend, *([gewaehlt] if gewaehlt else [])]
        ).order_by("name")
        feld.label_from_instance = lambda g: f"{g.name} ({g.kennung}, {g.zustand} °C)"
        feld.empty_label = "– keiner –"

    def clean(self):
        daten = super().clean()
        mild, warm = daten.get("grenze_mild"), daten.get("grenze_warm")
        if mild is not None and warm is not None and mild >= warm:
            self.add_error("grenze_warm", "Die zweite Grenze muss höher sein als die erste.")
        return daten

    def clean_vorheizen_raeume(self):
        return "\n".join(self.cleaned_data["vorheizen_raeume"])

    def _halbe_grade(self, feld):
        grad = self.cleaned_data[feld]
        if grad is not None and grad % Decimal("0.5"):
            raise forms.ValidationError("Bitte in halben Graden, z. B. 21 oder 21,5.")
        return grad

    def clean_komfort_grad(self):
        return self._halbe_grade("komfort_grad")

    def clean_absenk_grad(self):
        return self._halbe_grade("absenk_grad")


class _GeraetWahl(forms.ModelMultipleChoiceField):
    widget = forms.CheckboxSelectMultiple

    def label_from_instance(self, g):
        return f"{g.raum} – {g.name}" if g.raum else g.name


class VorheizenForm(forms.ModelForm):
    """Ein Raum soll zu einer Uhrzeit warm sein (ADR 0252): einmal oder jede Woche."""

    EINMAL, WOECHENTLICH = "einmal", "woechentlich"
    wiederholung = forms.ChoiceField(
        label="Wann", widget=forms.RadioSelect, initial=EINMAL,
        choices=[(EINMAL, "Einmal an einem Tag"), (WOECHENTLICH, "Jede Woche")],
    )  # fmt: skip
    tage = forms.MultipleChoiceField(label="Jede Woche am", required=False,
                                     choices=Vorheizen.WOCHENTAGE,
                                     widget=forms.CheckboxSelectMultiple)  # fmt: skip
    grad = forms.TypedChoiceField(label="Heizkörper stellen auf", required=False,
                                  coerce=lambda w: w, empty_value=None)  # fmt: skip

    class Meta:
        model = Vorheizen
        fields = ["titel", "wiederholung", "datum", "tage", "ankunft", "heizkoerper", "grad",
                  "schalter", "aktiv"]  # fmt: skip
        widgets = {"ankunft": forms.TimeInput(attrs={"type": "time"}, format="%H:%M")}

    def __init__(self, *args, **kwargs):
        from apps.gebaeude import ablauf, vorheizen
        from apps.konten.forms import DatumEingabe

        super().__init__(*args, **kwargs)
        p = self.instance
        self.fields["datum"].widget = DatumEingabe()
        self.fields["datum"].help_text = "Nur bei „Einmal an einem Tag“."
        # Zur Wahl, was freigegeben ist; gespeicherte, die es nicht mehr sind, bleiben wählbar
        alt_h = list(p.heizkoerper.values_list("pk", flat=True)) if p.pk else []
        alt_s = list(p.schalter.values_list("pk", flat=True)) if p.pk else []
        self.fields["heizkoerper"] = _GeraetWahl(
            label="Heizkörper", required=False,
            queryset=Geraet.objects.filter(
                pk__in=[*vorheizen.heizkoerper().values_list("pk", flat=True), *alt_h]
            ).order_by("raum", "name"))  # fmt: skip
        self.fields["schalter"] = _GeraetWahl(
            label="Komfortschaltung einschalten", required=False,
            queryset=Geraet.objects.filter(
                pk__in=[*vorheizen.komfortschalter().values_list("pk", flat=True), *alt_s]
            ).order_by("raum", "name"))  # fmt: skip
        wahl = [("", "– nicht stellen –")]
        wahl += [(f"{v.grad:.1f}", f"{v.name} ({ablauf._grad_text(v.grad)} °C)")
                 for v in ablauf.vorgaben()]  # fmt: skip
        grad = ablauf.GRAD_VON
        while grad <= ablauf.GRAD_BIS:
            wahl.append((f"{grad:.1f}", f"{ablauf._grad_text(grad)} °C"))
            grad += ablauf.SCHRITT
        if p.grad is not None and f"{p.grad:.1f}" not in dict(wahl):
            wahl.append((f"{p.grad:.1f}", f"{ablauf._grad_text(p.grad)} °C"))
        self.fields["grad"].choices = wahl
        self.fields["grad"].help_text = "Gilt für alle angehakten Heizkörper."
        if p.pk:
            self.initial["wiederholung"] = self.WOECHENTLICH if p.wiederkehrend else self.EINMAL
            self.initial["tage"] = [str(t) for t in p.tage]
            if p.grad is not None:
                self.initial["grad"] = f"{p.grad:.1f}"
        else:
            del self.fields["aktiv"]

    def clean_grad(self):
        from apps.gebaeude import ablauf

        wert = self.cleaned_data.get("grad")
        if wert in (None, ""):
            return None
        try:
            return ablauf.grad_lesen(wert)
        except ablauf.GebaeudeFehler as fehler:
            raise forms.ValidationError(str(fehler)) from None

    def clean(self):
        from django.utils import timezone

        daten = super().clean()
        if daten.get("wiederholung") == self.WOECHENTLICH:
            if not daten.get("tage"):
                self.add_error("tage", "Bitte mindestens einen Wochentag anhaken.")
            daten["datum"] = None
        else:
            daten["tage"] = []
            datum = daten.get("datum")
            if datum is None:
                self.add_error("datum", "Bitte das Datum eintragen.")
            elif datum < timezone.localdate() and not self.instance.pk:
                self.add_error("datum", "Das Datum liegt in der Vergangenheit.")
        heiz, schalter = daten.get("heizkoerper"), daten.get("schalter")
        if heiz and daten.get("grad") is None:
            self.add_error("grad", "Bitte wählen, auf welche Temperatur die Heizkörper sollen.")
        if not heiz and not schalter:
            raise forms.ValidationError("Bitte mindestens einen Heizkörper oder eine "
                                        "Komfortschaltung anhaken.")  # fmt: skip
        return daten

    def save(self, commit=True):
        p = super().save(commit=False)
        p.wochentage = ",".join(sorted(self.cleaned_data.get("tage") or []))
        p.datum = self.cleaned_data.get("datum")
        p.grad = self.cleaned_data.get("grad")
        if self.has_changed() and p.erledigt_fuer and p.erledigt_fuer > _jetzt():
            p.erledigt_fuer = None  # geändert, bevor die Ankunft da war: gilt wieder
        geaendert = set(self.changed_data)
        if p.pk and {"datum", "ankunft", "wiederholung", "tage"} & geaendert and "aktiv" not in \
                geaendert:  # fmt: skip
            p.aktiv = True  # einmal vorgeheizt und neu angesetzt: wieder aktiv
        if commit:
            p.save()
            self.save_m2m()
        return p


def _jetzt():
    from django.utils import timezone

    return timezone.now()
