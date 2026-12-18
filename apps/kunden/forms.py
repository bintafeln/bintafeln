from django import forms

from apps.core.auswahl import MERKZEICHEN, merkzeichen_liste
from apps.kunden.models import KundenEinstellungen, Zusatzfeld


class KundenEinstellungenForm(forms.ModelForm):
    export_felder = forms.MultipleChoiceField(
        label="Spalten der Kundenliste und des Exports", required=False,
        widget=forms.CheckboxSelectMultiple,
        help_text="Erscheinen in „Kunden einsehen“ und in der CSV-Datei; jede Person kann in der "
        "Liste einzelne ausblenden. Leer = Kundennummer, Vorname, Nachname, Kundengruppe, "
        "Ausgabetage, Uhrzeit, Personen, Status, Ausweis, letzter Besuch. Kontaktdaten, "
        "Kontostand und Art.-9-Felder bleiben ohne das passende Recht leer.",
    )  # fmt: skip

    sb_merkzeichen = forms.MultipleChoiceField(
        label=KundenEinstellungen._meta.get_field("sb_merkzeichen").verbose_name, required=False,
        widget=forms.CheckboxSelectMultiple,
        help_text=KundenEinstellungen._meta.get_field("sb_merkzeichen").help_text,
    )  # fmt: skip

    sb_immer_merkzeichen = forms.MultipleChoiceField(
        label=KundenEinstellungen._meta.get_field("sb_immer_merkzeichen").verbose_name,
        required=False, widget=forms.CheckboxSelectMultiple,
        help_text=KundenEinstellungen._meta.get_field("sb_immer_merkzeichen").help_text,
    )  # fmt: skip

    class Meta:
        model = KundenEinstellungen
        fields = [
            "telefon_erfassen",
            "email_erfassen",
            "staatsangehoerigkeit_erfassen",
            "familienstand_erfassen",
            "bemerkungen_importieren",
            "kind_bis_alter",
            "ausweis_gueltig_monate",
            "ausweis_bis_monatsende",
            "abholungen_aufbewahren_jahre",
            "zugriffe_aufbewahren_tage",
            "historie_aufbewahren_jahre",
            "selbst_gefuehrt",
            "gruppe_behalten",
            "status_nach_ausweis",
            "herausnehmen_nach_tagen",
            "herausnehmen_sperre_monate",
            "verstorben_loeschen_monate",
            "ausweis_notiz_tage",
            "verlegung_vorlauf_wochen",
            "nachfrist_sichtbar_tage",
            "export_felder",
            "verlaengern_regel",
            "verlaengern_ab_alter",
            "verlaengern_felder",
            "verlaengern_einkommensarten",
            "verlaengern_ablehnung",
            "verlaengern_sonst_pausieren_monate",
            "verlaengern_fruehestens_tage",
            "krankmeldung",
            "sb_ab_gdb",
            "sb_merkzeichen",
            "sb_immer_merkzeichen",
            "sb_ausweis_vorgelegt",
        ]
        widgets = {
            "verlaengern_felder": forms.CheckboxSelectMultiple,
            "verlaengern_einkommensarten": forms.CheckboxSelectMultiple,
        }

    def __init__(self, *args, **kwargs):
        from apps.kunden import export

        super().__init__(*args, **kwargs)
        self.fields["export_felder"].choices = export.auswahl()
        self.fields["sb_merkzeichen"].choices = [(c, f"{c} ({b})") for c, b in MERKZEICHEN]
        self.initial["sb_merkzeichen"] = merkzeichen_liste(self.instance.sb_merkzeichen)
        self.fields["sb_immer_merkzeichen"].choices = self.fields["sb_merkzeichen"].choices
        self.initial["sb_immer_merkzeichen"] = merkzeichen_liste(self.instance.sb_immer_merkzeichen)
        self.initial["export_felder"] = self.instance.export_felder or export.VORGABE
        if not self.instance.status_nach_ausweis:
            from apps.kunden import status

            liste = status.betroffene()
            sperre = sum(1 for _, neu in liste if neu == "gesperrt")
            feld = self.fields["status_nach_ausweis"]
            feld.help_text += (
                f" Das beträfe heute {len(liste)} Kunde{'n' if len(liste) != 1 else ''}: "
                f"{sperre} auf „gesperrt“ (Sperre eingetragen), {len(liste) - sperre} auf "
                "„pausiert“ (Ausweis abgelaufen)."
            )

    def clean_sb_merkzeichen(self):
        return ", ".join(merkzeichen_liste(", ".join(self.cleaned_data["sb_merkzeichen"])))

    def clean_sb_immer_merkzeichen(self):
        return ", ".join(merkzeichen_liste(", ".join(self.cleaned_data["sb_immer_merkzeichen"])))

    def clean_export_felder(self):
        from apps.kunden import export

        gewaehlt = set(self.cleaned_data["export_felder"])
        return [k for k, _ in export.auswahl() if k in gewaehlt]


class ZusatzfeldForm(forms.ModelForm):
    class Meta:
        model = Zusatzfeld
        fields = [
            "schluessel",
            "bezeichnung",
            "gilt_fuer",
            "typ",
            "optionen",
            "besondere_kategorie",
            "aktiv",
            "einlass",
            "ausweis",
            "kuerzel",
        ]
        widgets = {"optionen": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            # Der Schlüssel verbindet gespeicherte Werte und Importspalte; nicht mehr änderbar.
            self.fields["schluessel"].disabled = True
        if self.instance.fest:
            # Mitgelieferte Merkmale: Art bleibt fest, damit Einlass und Ausweis sie verstehen
            for name in ("gilt_fuer", "typ", "optionen"):
                self.fields[name].disabled = True

    def clean(self):
        daten = super().clean()
        if daten.get("typ") != Zusatzfeld.Typ.JA_NEIN:
            daten["einlass"], daten["ausweis"] = False, ""
        if daten.get("ausweis") == "kuerzel" and not daten.get("kuerzel"):
            self.add_error("kuerzel", "Bitte ein Kürzel für den Ausweis angeben.")
        return daten
