import datetime as dt
from collections import Counter

from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.core.forms import Mehrfachauswahl
from apps.konten.forms import DatumEingabe
from apps.konten.models import Benutzer
from apps.personal import arbeitszeit
from apps.personal.models import (
    Abwesenheit,
    Arbeitsvertrag,
    ArbeitszeitEinstellungen,
    Stunden,
    Urlaubsjahr,
    Zeitbuchung,
)


class VertragForm(forms.ModelForm):
    # Entweder Stundenlohn oder Monatslohn eingeben (ADR 0018): Ein fester Monatslohn ist
    # maßgeblich – er bleibt genau so stehen, der Stundenlohn wird daraus gerundet. Wird nur der
    # Stundenlohn eingegeben, ergibt sich der Monatslohn daraus.
    class Meta:
        model = Arbeitsvertrag
        fields = [
            "beginn", "ende", "taetigkeit", "wochenstunden", "urlaubstage", "stundenlohn",
            "monatslohn", "stundenkonto", "stundenkonto_ab", "bemerkung",
        ]  # fmt: skip
        widgets = {
            "beginn": DatumEingabe(),
            "ende": DatumEingabe(),
            "stundenkonto_ab": DatumEingabe(),
            "bemerkung": forms.Textarea(attrs={"rows": 2}),
        }
        localized_fields = ["wochenstunden", "urlaubstage", "stundenlohn", "monatslohn"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields[
            "stundenlohn"
        ].help_text = (
            "Eins von beiden genügt. Aus einem festen Monatslohn wird er berechnet und gerundet."
        )
        self.fields["monatslohn"].help_text = (
            "Ein fester Monatslohn bleibt genau so stehen (maßgeblich); der Stundenlohn wird "
            "daraus gerundet. Eins von beiden genügt."
        )

    def clean(self):
        from apps.personal import berechnung

        daten = super().clean()
        wochenstunden = daten.get("wochenstunden")
        stundenlohn, monat = daten.get("stundenlohn"), daten.get("monatslohn")
        if monat is not None:
            # Der Monatslohn ist maßgeblich: er bleibt unverändert, der Stundenlohn ergibt sich
            # (gerundet) aus ihm – ein zugleich eingegebener Stundenlohn wird überschrieben.
            if not wochenstunden:
                self.add_error("wochenstunden",
                               "Für die Umrechnung werden Wochenstunden gebraucht.")  # fmt: skip
            else:
                daten["stundenlohn"] = berechnung.stundenlohn_aus_monat(monat, wochenstunden)
        elif stundenlohn is not None:
            # Nur Stundenlohn: Monatslohn als Anzeigewert daraus berechnen.
            daten["monatslohn"] = berechnung.monatslohn(stundenlohn, wochenstunden)
        return daten


class AbwesenheitForm(forms.ModelForm):
    class Meta:
        model = Abwesenheit
        fields = ["art", "von", "bis", "tage", "au_vorgelegt", "bemerkung"]
        widgets = {"von": DatumEingabe(), "bis": DatumEingabe()}
        localized_fields = ["tage"]


class UrlaubsjahrForm(forms.ModelForm):
    class Meta:
        model = Urlaubsjahr
        fields = ["anspruch", "verfall_am"]
        widgets = {"verfall_am": DatumEingabe()}
        localized_fields = ["anspruch"]


class StundenForm(forms.ModelForm):
    class Meta:
        model = Stunden
        fields = ["datum", "stunden", "bemerkung"]
        widgets = {"datum": DatumEingabe()}
        localized_fields = ["stunden"]


class UhrzeitEingabe(forms.TimeInput):
    input_type = "time"

    def __init__(self, **kwargs):
        super().__init__(format="%H:%M", **kwargs)


class ZeitbuchungForm(forms.Form):
    """Nachtragen oder Korrigieren einer Zeitbuchung durch das Personal."""

    datum = forms.DateField(label="Datum", widget=DatumEingabe())
    kommen = forms.TimeField(label="Kommen", widget=UhrzeitEingabe())
    pause_von = forms.TimeField(label="Pause von", required=False, widget=UhrzeitEingabe())
    pause_bis = forms.TimeField(label="Pause bis", required=False, widget=UhrzeitEingabe())
    gehen = forms.TimeField(
        label="Gehen", required=False, widget=UhrzeitEingabe(), help_text="Leer = noch offen."
    )
    bemerkung = forms.CharField(
        label="Grund der Korrektur", max_length=200, help_text="z. B. „Gehen vergessen“."
    )

    # Eine Pause teilt die Zeit in zwei Buchungen: Kommen–Pause von und Pause bis–Gehen. So
    # zählt sie wie eine gestempelte Pause (Lücke zwischen Gehen und erneutem Kommen).
    zweite: Zeitbuchung | None = None

    def __init__(self, data=None, *, buchung: Zeitbuchung, **kwargs):
        self.buchung = buchung
        if buchung.pk and data is None:
            beginn = timezone.localtime(buchung.beginn)
            kwargs["initial"] = {
                "datum": beginn.date(),
                "kommen": beginn.time(),
                "gehen": timezone.localtime(buchung.ende).time() if buchung.ende else None,
                "bemerkung": buchung.bemerkung,
            }
        super().__init__(data, **kwargs)

    def clean(self):
        daten = super().clean()
        if self.errors:
            return daten
        zeitzone = timezone.get_current_timezone()
        b = self.buchung
        b.beginn = dt.datetime.combine(daten["datum"], daten["kommen"], zeitzone)
        gehen = daten.get("gehen")
        b.ende = dt.datetime.combine(daten["datum"], gehen, zeitzone) if gehen else None
        b.bemerkung = daten["bemerkung"]
        von, bis = daten.get("pause_von"), daten.get("pause_bis")
        if von or bis:
            if not (von and bis and gehen):
                raise ValidationError("Für eine Pause bitte „Pause von“, „Pause bis“ und „Gehen“ "
                                      "eintragen.")  # fmt: skip
            if not daten["kommen"] < von < bis < gehen:
                raise ValidationError("Die Pause muss zwischen „Kommen“ und „Gehen“ liegen "
                                      "(Kommen < Pause von < Pause bis < Gehen).")  # fmt: skip
            self.zweite = Zeitbuchung(benutzer=b.benutzer, bemerkung=b.bemerkung,
                                      beginn=dt.datetime.combine(daten["datum"], bis, zeitzone),
                                      ende=b.ende)  # fmt: skip
            b.ende = dt.datetime.combine(daten["datum"], von, zeitzone)
        try:
            b.clean()
        except ValidationError as fehler:
            raise ValidationError(fehler.message_dict["ende"]) from None
        for buchung in (b, self.zweite):
            andere = buchung and arbeitszeit.ueberschneidung(buchung)
            if andere and andere.pk != b.pk:
                raise ValidationError(f"Überschneidet sich mit der Buchung {andere}.")
        return daten


class ArbeitszeitEinstellungenForm(forms.ModelForm):
    # Welche Ehrenamtlichen stempeln, wenn nicht alle stempeln: gespeichert bei der Person
    # (``Benutzer.zeiterfassung`` = „stempelt (immer)“), hier nur gesammelt auswählbar.
    stempelnde = forms.ModelMultipleChoiceField(
        label="Diese Ehrenamtlichen stempeln",
        queryset=Benutzer.objects.none(),
        required=False,
        widget=Mehrfachauswahl(leer="niemand einzeln ausgewählt"),
        help_text="Wer hier ein Häkchen hat, stempelt – auch wenn „Auch Ehrenamtliche stempeln“ "
        "ausgeschaltet ist. Ist es eingeschaltet, stempeln ohnehin alle Ehrenamtlichen.",
    )

    class Meta:
        model = ArbeitszeitEinstellungen
        fields = ["aktiv", "nur_am_monitor", "ehrenamtliche_stempeln", "stempelnde",
                  "pausen_automatisch", "offen_hoechstens_stunden"]  # fmt: skip

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        feld = self.fields["stempelnde"]
        # wie die Mitarbeitendenliste: ohne die Konten der Ausgabestellen
        feld.queryset = Benutzer.objects.filter(
            is_active=True, stelle__isnull=True, beschaeftigung=Benutzer.Beschaeftigung.EHRENAMTLICH
        ).order_by("last_name", "first_name", "username")
        # Mehrere Konten mit demselben Namen unterscheidet der Benutzername
        namen = Counter(str(b) for b in feld.queryset)
        feld.label_from_instance = lambda b: f"{b} ({b.username})" if namen[str(b)] > 1 else str(b)
        feld.initial = list(feld.queryset.filter(zeiterfassung=Benutzer.Zeiterfassung.AN))

    def save(self, commit=True):
        """Häkchen gesetzt: „stempelt (immer)“. Häkchen entfernt: wieder „wie in den Einstellungen
        der Tafel“. Wer auf „stempelt nicht“ steht und kein Häkchen bekommt, bleibt so."""
        einstellungen = super().save(commit)
        an, standard = Benutzer.Zeiterfassung.AN, Benutzer.Zeiterfassung.STANDARD
        gewaehlt = {b.pk for b in self.cleaned_data["stempelnde"]}
        for b in self.fields["stempelnde"].queryset:
            neu = an if b.pk in gewaehlt else standard if b.zeiterfassung == an else b.zeiterfassung
            if neu != b.zeiterfassung:
                b.zeiterfassung = neu
                b.save(update_fields=["zeiterfassung"])  # einzeln: steht im Änderungsprotokoll
        return einstellungen


class ArbeitsorteForm(forms.ModelForm):
    """Adressen der Arbeitsorte für das automatische „Kommen“ und die Ruhezeit (ADR 0231).
    Nur mit dem Recht ``einstellungen.arbeitsorte``."""

    class Meta:
        model = ArbeitszeitEinstellungen
        fields = ["arbeitsort_1", "arbeitsort_2", "arbeitsort_3", "ruhe_minuten"]
        help_texts = {
            "arbeitsort_1": "Internet-Adresse (IP), unter der die Tafel nach außen erscheint, "
            "z. B. 203.0.113.7 – oder ein ganzes Netz wie 198.51.100.0/24. Leer = nicht genutzt.",
        }

    def _ort(self, feld):
        from apps.personal.automatisch import netz

        wert = self.cleaned_data.get(feld, "").strip()
        if not wert:
            return ""
        try:
            return str(netz(wert)).removesuffix("/32").removesuffix("/128")
        except ValueError:
            raise ValidationError(
                "Keine gültige Adresse. Beispiele: 203.0.113.7, 198.51.100.0/24 oder 2001:db8::/48."
            ) from None

    def clean_arbeitsort_1(self):
        return self._ort("arbeitsort_1")

    def clean_arbeitsort_2(self):
        return self._ort("arbeitsort_2")

    def clean_arbeitsort_3(self):
        return self._ort("arbeitsort_3")
