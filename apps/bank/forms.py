from decimal import Decimal

from django import forms
from django.core.validators import RegexValidator
from django.db import models
from django.utils import timezone

from apps.adressen.models import Adresse
from apps.bank.models import (
    BankEinstellungen,
    Bankkonto,
    Bankzugang,
    FinanzberichtEinstellungen,
    Kategorie,
)
from apps.core.forms import Mehrfachauswahl
from apps.konten.forms import DatumEingabe


def _feld(feld, **angaben):
    """Adressen ohne „https://“ davor gelten als https (Vorgabe ab Django 6)."""
    if isinstance(feld, models.URLField):
        angaben["assume_scheme"] = "https"
    return feld.formfield(**angaben)


def pin_feld(pflicht: bool) -> forms.CharField:
    return forms.CharField(
        label="Online-Banking-PIN", required=pflicht, strip=False, max_length=100,
        widget=forms.PasswordInput(attrs={"autocomplete": "off"}),
        help_text="" if pflicht else "Leer lassen, um die gespeicherte PIN zu verwenden.",
    )  # fmt: skip


class ZugangForm(forms.ModelForm):
    """Angaben zur Bank; beim Anlegen und wenn sich etwas ändert, wird neu verbunden."""

    class Meta:
        model = Bankzugang
        fields = ["name", "blz", "adresse", "anmeldename", "kunde"]
        formfield_callback = _feld

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["pin"] = pin_feld(not self.instance.pin_gespeichert)

    def clean_blz(self):
        blz = self.cleaned_data["blz"].replace(" ", "")
        if not (blz.isdigit() and len(blz) == 8):
            raise forms.ValidationError("Die Bankleitzahl hat acht Ziffern.")
        return blz

    def clean_adresse(self):
        adresse = self.cleaned_data["adresse"]
        if not adresse.startswith("https://"):
            raise forms.ValidationError("Die Adresse muss mit https:// beginnen.")
        return adresse


API_ANGABE = r"^[A-Za-z0-9_-]{10,200}\Z"
API_FEHLER = "Bitte genau so eintragen, wie PayPal es anzeigt (ohne Leerzeichen)."


class PaypalForm(forms.ModelForm):
    """PayPal-Zugang über die REST-API (ADR 0207): Client-ID und Secret einer App bei PayPal. Das
    Secret wird verschlüsselt gespeichert und nie wieder angezeigt."""

    class Meta:
        model = Bankzugang
        fields = ["name", "anmeldename", "sandbox"]
        labels = {"anmeldename": "Client-ID"}
        help_texts = {
            "name": "Zum Wiedererkennen, z. B. „PayPal“.",
            "anmeldename": "Aus der App bei PayPal (developer.paypal.com → „Apps & Credentials“).",
        }  # fmt: skip

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["anmeldename"].validators.append(RegexValidator(API_ANGABE, API_FEHLER))
        vorhanden = bool(self.instance.pk and self.instance.pin_gespeichert)
        self.fields["secret"] = forms.CharField(
            label="Secret", max_length=200, strip=True, required=not vorhanden,
            widget=forms.PasswordInput(attrs={"autocomplete": "off"}),
            validators=[RegexValidator(API_ANGABE, API_FEHLER)],
            help_text="Leer lassen, um das gespeicherte Secret zu behalten." if vorhanden
            else "Steht bei PayPal unter der Client-ID („Secret key“).",
        )  # fmt: skip
        self.order_fields(["name", "anmeldename", "secret", "sandbox"])


class PinForm(forms.Form):
    """Die PIN für einen einzelnen Auftrag."""

    def __init__(self, *args, zugang: Bankzugang, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["pin"] = pin_feld(not zugang.pin_gespeichert)


class SpeichernForm(forms.Form):
    """PIN aufbewahren und automatischer Abruf – entscheidet nur die Person selbst."""

    pin_speichern = forms.BooleanField(
        label="PIN verschlüsselt speichern", required=False,
        help_text="Dann fragt bintafeln beim Abruf nicht mehr danach. Ohne Haken geben Sie die "
        "PIN bei jedem Abruf ein.",
    )  # fmt: skip
    naechtlich = forms.BooleanField(
        label="Jede Nacht automatisch abrufen", required=False,
        help_text="Nur mit gespeicherter PIN. Verlangt die Bank eine neue Freigabe in der App, "
        "bekommen Sie eine Nachricht; bis dahin ruht der automatische Abruf.",
    )  # fmt: skip
    pin = pin_feld(False)

    def __init__(self, *args, zugang: Bankzugang, **kwargs):
        super().__init__(*args, **kwargs)
        self.zugang = zugang
        self.fields["pin"].help_text = "Nur nötig, wenn Sie die PIN neu speichern lassen."
        if zugang.paypal:  # keine PIN: der Schlüssel ist immer gespeichert
            del self.fields["pin_speichern"], self.fields["pin"]
            self.fields["naechtlich"].help_text = ""

    def clean(self):
        daten = super().clean()
        if self.zugang.paypal:
            return daten
        if daten.get("naechtlich") and not daten.get("pin_speichern"):
            self.add_error("naechtlich", "Der automatische Abruf braucht die gespeicherte PIN.")
        if daten.get("pin_speichern") and not daten.get("pin") and not self.zugang.pin_gespeichert:
            self.add_error("pin", "Bitte die PIN eintragen, die gespeichert werden soll.")
        return daten


class EinstellungenForm(forms.ModelForm):
    class Meta:
        model = BankEinstellungen
        fields = ["tage_zurueck", "nachts_um", "nur_eingaenge", "eindeutige_automatisch",
                  "beleg_dpi", "glaeubiger_id"]  # fmt: skip

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Auswahl mit Vorgabe: fehlt die Angabe (ältere Seite im Browser), bleibt der Wert
        self.fields["beleg_dpi"].required = False

    def clean_beleg_dpi(self):
        wert = self.cleaned_data.get("beleg_dpi")
        return self.instance.beleg_dpi if wert in (None, "") else wert

    def clean_glaeubiger_id(self):
        from apps.bank.lastschriften import glaeubiger_id_gueltig

        wert = "".join(self.cleaned_data["glaeubiger_id"].split()).upper()
        if wert and not glaeubiger_id_gueltig(wert):
            raise forms.ValidationError(
                "Diese Gläubiger-ID stimmt nicht (Form DE98ZZZ09999999999, Prüfziffer). "
                "Bitte prüfen."
            )
        return wert

    def clean_tage_zurueck(self):
        tage = self.cleaned_data["tage_zurueck"]
        if not 1 <= tage <= 90:
            raise forms.ValidationError("Bitte 1 bis 90 Tage.")
        return tage

    def clean_nachts_um(self):
        stunde = self.cleaned_data["nachts_um"]
        if stunde > 23:
            raise forms.ValidationError("Bitte eine Stunde von 0 bis 23.")
        return stunde


class KategorieForm(forms.ModelForm):
    class Meta:
        model = Kategorie
        fields = ["name", "ober", "aktiv", "personen"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # nur eine Ebene: Unterkategorien haben selbst keine
        oben = Kategorie.objects.filter(ober__isnull=True).exclude(pk=self.instance.pk)
        self.fields["ober"].queryset = oben
        self.fields["ober"].empty_label = "– (eigene Kategorie)"

    def clean_ober(self):
        ober = self.cleaned_data["ober"]
        if ober and self.instance.pk and self.instance.unter.exists():
            raise forms.ValidationError("Diese Kategorie hat selbst Unterkategorien und kann "
                                        "deshalb keine Unterkategorie werden.")  # fmt: skip
        return ober

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        andere = Kategorie.objects.filter(name__iexact=name).exclude(pk=self.instance.pk)
        if andere.exists():
            raise forms.ValidationError("Diese Kategorie gibt es schon.")
        return name


class KontostandForm(forms.ModelForm):
    """Kontostand von Hand, wenn die Bank keinen liefert."""

    class Meta:
        model = Bankkonto
        fields = ["stand_von_hand", "stand_von_hand_am"]
        localized_fields = ["stand_von_hand"]
        widgets = {"stand_von_hand_am": DatumEingabe()}

    def clean(self):
        daten = super().clean()
        stand, am = daten.get("stand_von_hand"), daten.get("stand_von_hand_am")
        if (stand is None) != (am is None):
            raise forms.ValidationError("Bitte Kontostand und Tag zusammen angeben (oder beide "
                                        "leeren).")  # fmt: skip
        if am and am > timezone.localdate():
            raise forms.ValidationError("Der Tag liegt in der Zukunft.")
        return daten


class KasseForm(forms.ModelForm):
    """Ein Konto ohne Bank (z. B. Barkasse): Name, Bestand an einem Tag und – nach dem Anlegen –
    der gezählte Bestand (Kassensturz)."""

    class Meta:
        model = Bankkonto
        fields = ["bezeichnung", "stand_von_hand", "stand_von_hand_am", "standard_kategorie",
                  "gezaehlt", "gezaehlt_am"]  # fmt: skip
        localized_fields = ["stand_von_hand", "gezaehlt"]
        widgets = {"stand_von_hand_am": DatumEingabe(), "gezaehlt_am": DatumEingabe()}
        labels = {"stand_von_hand": "Bestand", "stand_von_hand_am": "Bestand am Ende des Tages"}
        help_texts = {
            "bezeichnung": "Zum Beispiel „Barkasse“.",
            "stand_von_hand": "In Euro. Von diesem Bestand aus rechnet bintafeln mit den "
            "Buchungen weiter.",
            "stand_von_hand_am": "Buchungen ab dem Tag danach kommen dazu.",
            "gezaehlt": "Kassensturz: was beim Zählen wirklich in der Kasse war.",
        }  # fmt: skip

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ("bezeichnung", "stand_von_hand", "stand_von_hand_am"):
            self.fields[name].required = True
        self.fields["standard_kategorie"].queryset = Kategorie.objects.filter(
            models.Q(aktiv=True) | models.Q(pk=self.instance.standard_kategorie_id)
        ).select_related("ober")
        self.fields["standard_kategorie"].empty_label = "– (keine Vorgabe)"
        if not self.instance.pk:  # gezählt wird erst, wenn es das Konto gibt
            del self.fields["gezaehlt"], self.fields["gezaehlt_am"]

    def clean(self):
        daten = super().clean()
        heute = timezone.localdate()
        for feld in ("stand_von_hand_am", "gezaehlt_am"):
            if daten.get(feld) and daten[feld] > heute:
                self.add_error(feld, "Der Tag liegt in der Zukunft.")
        if (daten.get("gezaehlt") is None) != (daten.get("gezaehlt_am") is None):
            raise forms.ValidationError("Bitte gezählten Bestand und Tag zusammen angeben (oder "
                                        "beide leeren).")  # fmt: skip
        return daten


class BuchungForm(forms.Form):
    """Eine Buchung von Hand in ein Konto ohne Bank."""

    datum = forms.DateField(label="Datum", widget=DatumEingabe())
    richtung = forms.ChoiceField(
        label="Art", choices=[("ein", "Einnahme"), ("aus", "Ausgabe")], widget=forms.RadioSelect,
    )  # fmt: skip
    betrag = forms.DecimalField(label="Betrag in Euro", max_digits=12, decimal_places=2,
                                min_value=Decimal("0.01"), localize=True)  # fmt: skip
    name = forms.CharField(label="Von / An", max_length=200, required=False,
                           help_text="Von wem das Geld kam oder an wen es ging.")  # fmt: skip
    zweck = forms.CharField(label="Verwendungszweck", max_length=500, required=False)
    kategorie = forms.ModelChoiceField(label="Kategorie", queryset=Kategorie.objects.none(),
                                       required=False, empty_label="–")  # fmt: skip
    umbuchung = forms.BooleanField(
        label="Umbuchung zwischen eigenen Konten", required=False,
        help_text="Zum Beispiel Bargeld zur Bank gebracht oder von der Bank geholt. Zählt weder "
        "als Einnahme noch als Ausgabe und ist nie eine Spende.",
    )  # fmt: skip

    beleg = forms.FileField(
        label="Beleg", required=False,
        help_text="Foto (JPG, PNG, WebP) oder PDF der Quittung, bis 10 MB. Am Handy lässt sich "
        "der Beleg gleich fotografieren.",
        widget=forms.ClearableFileInput(attrs={"accept": "image/*,application/pdf"}),
    )  # fmt: skip

    def __init__(self, *args, umsatz=None, konto=None, namen_adresse="", **kwargs):
        """``konto``: bei einer neuen Buchung kommt seine Kategorie als Vorgabe; ``namen_adresse``:
        Adresse, die beim Tippen Namen aus dem Adressbuch vorschlägt (leer = keine Vorschläge)."""
        if umsatz is not None:
            kwargs["initial"] = {
                "datum": umsatz.datum, "richtung": "aus" if umsatz.betrag < 0 else "ein",
                "betrag": abs(umsatz.betrag), "name": umsatz.name, "zweck": umsatz.zweck,
                "kategorie": umsatz.kategorie_id, "umbuchung": umsatz.umbuchung,
            }  # fmt: skip
        else:
            vorgabe = konto.standard_kategorie_id if konto else None
            # Ausgaben sind in der Barkasse der Regelfall
            kwargs["initial"] = {"datum": timezone.localdate(), "richtung": "aus",
                                 "kategorie": vorgabe}  # fmt: skip
        super().__init__(*args, **kwargs)
        # halb getippt wäre ein falscher Betrag (sofortiges Speichern erst beim Verlassen)
        self.fields["betrag"].widget.attrs["data-autosave-spaet"] = ""
        if namen_adresse:
            # ab drei Buchstaben Namen aus dem Adressbuch anbieten; frei tippen bleibt möglich
            self.fields["name"].widget.attrs.update({
                "list": "kasse-namen", "autocomplete": "off", "hx-get": namen_adresse,
                "hx-trigger": "input changed delay:250ms", "hx-target": "#kasse-namen",
                "hx-swap": "innerHTML",
            })  # fmt: skip
            self.fields["name"].help_text = (
                "Von wem das Geld kam oder an wen es ging. Ab drei Buchstaben schlägt bintafeln "
                "Namen aus dem Adressbuch vor; ein anderer Name lässt sich trotzdem eintragen."
            )
        feld = self.fields["kategorie"]
        feld.queryset = Kategorie.objects.filter(
            models.Q(aktiv=True) | models.Q(pk=umsatz.kategorie_id if umsatz else None)
        )

    def clean(self):
        daten = super().clean()
        if not (daten.get("name") or daten.get("zweck")):
            raise forms.ValidationError("Bitte „Von / An“ oder einen Verwendungszweck eintragen.")
        return daten

    @property
    def betrag_mit_vorzeichen(self) -> Decimal:
        betrag = self.cleaned_data["betrag"]
        return -betrag if self.cleaned_data["richtung"] == "aus" else betrag


class KasseImportForm(forms.Form):
    datei = forms.FileField(
        label="Tabelle (CSV oder Excel)",
        help_text="Mit den Spalten „Datum“ (oder „Wertstellung“) und „Betrag“ (Ausgaben mit Minus) "
        "– oder „Einnahme“ und „Ausgabe“ –, dazu nach Wunsch „Empfänger/Auftraggeber“, "
        "„Verwendungszweck“, „Kategorie“ und „Stand“.",
    )  # fmt: skip

    def clean_datei(self):
        datei = self.cleaned_data["datei"]
        if datei.size > 5 * 1024 * 1024:
            raise forms.ValidationError("Die Datei ist größer als 5 MB.")
        return datei


class NeueAdresseForm(forms.ModelForm):
    """Neuer Spender aus einem Umsatz: nur das Nötigste, der Rest im Adressbuch."""

    anrede = forms.ChoiceField(label="Anrede", required=False)
    anrede2 = forms.ChoiceField(label="Anrede der zweiten Person", required=False)

    class Meta:
        model = Adresse
        fields = ["art", "anrede", "organisation", "vorname", "nachname",
                  "anrede2", "vorname2", "nachname2", "strasse", "plz", "ort", "email"]  # fmt: skip

    def __init__(self, *args, **kwargs):
        from apps.core.auswahl import ANREDEN, ANREDEN_ADRESSE, mit_vorhandenem

        super().__init__(*args, **kwargs)
        self.fields["anrede"].choices = mit_vorhandenem(ANREDEN_ADRESSE, "")
        # Zweite Person wie im Adressbuch: Ehepaare mit gemeinsamem Konto spenden zusammen
        self.fields["anrede2"].choices = mit_vorhandenem(ANREDEN, "")
        self.fields["vorname2"].help_text = (
            "Für Ehepaare und Gemeinschaftskonten: eine Adresse, eine Zuwendungsbestätigung, "
            "beide Namen."
        )
        self.fields["email"].help_text = (
            "Für den Versand der Zuwendungsbestätigung per E-Mail. Aus dem Umsatz vorbelegt, "
            "wenn dort eine steht – bitte prüfen."
        )

    def clean(self):
        daten = super().clean()
        if not (daten.get("organisation") or daten.get("nachname")):
            raise forms.ValidationError("Bitte einen Namen eintragen (Organisation oder Nachname).")
        return daten


class FinanzberichtForm(forms.ModelForm):
    """Den Finanzbericht vorbereiten (ADR 0263): Folien, Texte, Kategorien, Konten."""

    folien = forms.MultipleChoiceField(
        label="Folien zeigen", required=False, widget=forms.CheckboxSelectMultiple,
        choices=FinanzberichtEinstellungen.FOLIEN,
        help_text="Die Titelfolie ist immer dabei.",
    )  # fmt: skip
    field_order = ["folien", "untertitel", "anmerkung", "dank_titel", "dank_text", "ausgeblendet",
                   "zu_sonstiges", "ohne_folie", "konten_aus"]  # fmt: skip

    class Meta:
        model = FinanzberichtEinstellungen
        fields = ["untertitel", "anmerkung", "dank_titel", "dank_text", "ausgeblendet",
                  "zu_sonstiges", "ohne_folie", "konten_aus"]  # fmt: skip
        widgets = {
            "anmerkung": forms.Textarea(attrs={"rows": 3}),
            "ausgeblendet": Mehrfachauswahl(leer="keine"),
            "zu_sonstiges": Mehrfachauswahl(leer="keine"),
            "ohne_folie": Mehrfachauswahl(leer="keine"),
            "konten_aus": Mehrfachauswahl(leer="keine"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial["folien"] = sorted(self.instance.folien)
        # Nur übergeordnete Kategorien: Unterkategorien zählen ohnehin bei ihnen mit
        oben = Kategorie.objects.filter(ober__isnull=True).order_by("name")
        self.fields["zu_sonstiges"].queryset = oben
        # Hier jede Kategorie, auch einzelne Unterkategorien – nach Ober › Unter geordnet
        alle = sorted(Kategorie.objects.select_related("ober"), key=lambda k: k.voll.lower())
        self.fields["ausgeblendet"].queryset = Kategorie.objects.filter(pk__in=[k.pk for k in alle])
        self.fields["ausgeblendet"].choices = [(k.pk, k.voll) for k in alle]
        self.fields["ohne_folie"].queryset = oben.filter(unter__isnull=False).distinct()
        self.fields["konten_aus"].queryset = Bankkonto.objects.order_by(
            "reihenfolge", "bezeichnung"
        )

    def save(self, commit=True):
        gewaehlt = set(self.cleaned_data["folien"])
        self.instance.folien_aus = [k for k, _ in FinanzberichtEinstellungen.FOLIEN
                                    if k not in gewaehlt]  # fmt: skip
        return super().save(commit)


class BudgetForm(forms.ModelForm):
    """Ausblick: Budget fürs nächste Jahr (ADR 0263, Nachtrag). Aufschlag, Rundung und je Posten
    ein Betrag von Hand (leer = berechnet). ``zeilen`` sind die Planzeilen des gezeigten Jahres;
    Beträge anderer Posten bleiben beim Speichern stehen."""

    class Meta:
        model = FinanzberichtEinstellungen
        fields = ["budget_aufschlag", "budget_runden", "budget_nur_ausgaben"]

    def __init__(self, *args, zeilen=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.zeilen = list(zeilen)
        for i, z in enumerate(self.zeilen):
            self.fields[f"plan_{i}"] = forms.CharField(
                label=z.name, required=False, max_length=20,
                widget=forms.TextInput(attrs={"inputmode": "decimal", "size": 8,
                                              "placeholder": f"{z.berechnet:.0f}"}),
            )  # fmt: skip
            if z.von_hand is not None:
                self.initial[f"plan_{i}"] = format(z.von_hand.normalize(), "f").replace(".", ",")

    @property
    def plan_felder(self):
        """(Planzeile, Feld) für die Tabelle."""
        return [(z, self[f"plan_{i}"]) for i, z in enumerate(self.zeilen)]

    def clean(self):
        from apps.bank.finanzbericht import betrag_lesen

        daten = super().clean()
        for i in range(len(self.zeilen)):
            text = (daten.get(f"plan_{i}") or "").strip()
            if text and betrag_lesen(text) is None:
                self.add_error(f"plan_{i}", "Bitte einen Betrag eintragen, z. B. 1200.")
        return daten

    def save(self, commit=True):
        from apps.bank.finanzbericht import betrag_lesen

        von_hand = dict(self.instance.budget_von_hand or {})
        for i, z in enumerate(self.zeilen):
            wert = betrag_lesen(self.cleaned_data.get(f"plan_{i}"))
            if wert is None:
                von_hand.pop(z.schluessel, None)
            else:
                von_hand[z.schluessel] = str(wert)
        self.instance.budget_von_hand = von_hand
        return super().save(commit)
