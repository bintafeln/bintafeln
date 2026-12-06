from django import forms
from django.utils import timezone

from apps.adressen.models import Adresse
from apps.core.auswahl import (
    ANREDEN_ADRESSE,
    SACH_EINHEITEN,
    ZAHLUNGSWEG_OHNE_GELD,
    ZAHLUNGSWEGE,
    mit_vorhandenem,
)
from apps.konten.forms import DatumEingabe
from apps.spenden import spender
from apps.spenden.models import Spende, SpendenEinstellungen


class SpendeForm(forms.ModelForm):
    # Der Spender wird frei eingegeben; bintafeln sucht ihn im Adressbuch (spender.finden()).
    # ``adresse`` hält nur den schon gewählten Spender (beim Ändern oder aus dem Link).
    spender = forms.CharField(
        label="Spender", max_length=250, required=False,
        help_text="Namen eingeben. Ab drei Buchstaben schlägt bintafeln Spender aus dem Adressbuch "
        "vor. Steht er nicht darin, wird er mit diesem Namen neu im Adressbuch angelegt.",
    )  # fmt: skip
    adresse = forms.ModelChoiceField(
        queryset=Adresse.objects.all(), required=False, widget=forms.HiddenInput
    )
    zahlungsweg = forms.ChoiceField(label="Zahlungsweg", required=False)
    einheit = forms.ChoiceField(label="Einheit", required=False)

    ABSCHNITTE = [
        ("Spende", ["art", "spender", "datum", "betrag", "zweck", "belegnummer", "anmerkung"]),
        ("Geldspende", ["zahlungsweg", "mitgliedsbeitrag", "verzicht_aufwand"]),
        ("Sachspende", ["beschreibung", "menge", "einheit", "herkunft", "unterlagen"]),
    ]

    class Meta:
        model = Spende
        fields = ["art", "adresse", "datum", "betrag", "zweck", "belegnummer", "zahlungsweg",
                  "mitgliedsbeitrag",
                  "verzicht_aufwand", "beschreibung", "menge", "einheit", "herkunft",
                  "unterlagen", "anmerkung"]  # fmt: skip
        widgets = {"datum": DatumEingabe(), "art": forms.RadioSelect,
                   "anmerkung": forms.Textarea(attrs={"rows": 3})}  # fmt: skip
        localized_fields = ["betrag", "menge"]  # „50,00“ wie gewohnt

    def __init__(self, *args, namen_adresse="", **kwargs):
        """``namen_adresse``: Adresse, die beim Tippen Spender aus dem Adressbuch vorschlägt."""
        super().__init__(*args, **kwargs)
        s = self.instance
        self.neuer_spender = None  # neue Adresse aus dem frei eingegebenen Namen (in save())
        vorhanden = s.adresse if s.adresse_id else None
        if not vorhanden and str(self.initial.get("adresse", "")).isdigit():
            vorhanden = Adresse.objects.filter(pk=self.initial["adresse"]).first()
        if vorhanden:
            self.initial["adresse"] = vorhanden.pk
            self.initial["spender"] = spender.bezeichnung(vorhanden)
        attrs = self.fields["spender"].widget.attrs
        attrs.update({"autocomplete": "off", "data-autosave-spaet": ""})
        if namen_adresse:
            # Vorschläge als eigene Liste unter dem Feld (static/js/vorschlaege.js); ältere
            # Anfragen bricht htmx ab, damit beim Tippen nichts hängt
            attrs.update({
                "hx-get": namen_adresse, "hx-target": "#spender-vorschlaege",
                "hx-trigger": "input changed delay:300ms", "hx-sync": "this:replace",
                "hx-swap": "innerHTML", "aria-controls": "spender-vorschlaege",
            })  # fmt: skip
        self.fields["zahlungsweg"].choices = mit_vorhandenem(
            [("", "—")] + [(w, w) for w in ZAHLUNGSWEGE], s.zahlungsweg
        )
        self.fields["einheit"].choices = mit_vorhandenem(
            [("", "—")] + [(w, w) for w in SACH_EINHEITEN], s.einheit
        )
        from apps.mitglieder.models import MitgliederEinstellungen

        if not s.mitgliedsbeitrag and not MitgliederEinstellungen.mit_beitraegen():
            del self.fields["mitgliedsbeitrag"]
        if not s.pk and not self.initial.get("datum"):
            self.initial["datum"] = timezone.localdate()

    def abschnitte(self):
        return [(t, [self[n] for n in namen if n in self.fields]) for t, namen in self.ABSCHNITTE]

    def clean(self):
        daten = super().clean()
        text = (daten.get("spender") or "").strip()
        gewaehlt = daten.get("adresse")
        adresse = None
        if not text or (gewaehlt and text == spender.bezeichnung(gewaehlt)):
            adresse = gewaehlt  # wie vorbelegt (oder nur die Adresse geschickt)
        else:
            adresse, fehler = spender.finden(text)
            if fehler:
                self.add_error("spender", fehler)
            elif adresse is None:
                self.neuer_spender = spender.neue_adresse(text)
        if adresse is not None:
            daten["adresse"] = adresse
        elif not self.neuer_spender and "spender" not in self.errors:
            self.add_error("spender", "Bitte den Spender angeben.")
        # Verzicht auf Erstattung: Es fließt kein Geld – ohne Angabe gilt dieser Zahlungsweg
        if daten.get("verzicht_aufwand") and not daten.get("zahlungsweg"):
            daten["zahlungsweg"] = ZAHLUNGSWEG_OHNE_GELD
        return daten


class SpendenEinstellungenForm(forms.ModelForm):
    class Meta:
        model = SpendenEinstellungen
        fields = ["koerperschaft", "anschrift", "zwecke", "grundlage", "finanzamt", "steuernummer",
                  "bescheid_vom", "veranlagungszeitraum", "mitgliedsbeitraege_abziehbar",
                  "ort", "naechste_nummer", "maschinell_angezeigt", "belege_hochladen"]  # fmt: skip
        widgets = {"bescheid_vom": DatumEingabe(), "zwecke": forms.Textarea(attrs={"rows": 3})}


class DankForm(forms.Form):
    """Auswahl für Dankesbriefe (ADR 0056)."""

    vorlage = forms.ModelChoiceField(
        label="Vorlage", queryset=None,
        help_text="Serienbrief-Vorlage, z. B. mit {anrede}, {spendensumme}, {anzahl_spenden}.",
    )  # fmt: skip
    jahr = forms.TypedChoiceField(label="Jahr", coerce=int)
    art = forms.ChoiceField(label="Spender", initial="alle", widget=forms.RadioSelect)
    nur_offen = forms.BooleanField(
        label="Nur Spenden, für die noch kein Dankesbrief erstellt wurde",
        required=False,
        initial=True,
        help_text="Angehakt lassen, damit niemand zweimal Dank bekommt: Spenden, für die hier "
        "schon ein Dankesbrief erstellt wurde, bleiben weg. Haken entfernen, um alle Spenden "
        "des Jahres noch einmal anzuschreiben, z. B. wenn ein Ausdruck misslungen ist.",
    )
    mit_bestaetigungen = forms.BooleanField(
        label="Zuwendungsbestätigungen aus bintafeln beilegen", required=False, initial=True,
        help_text="Fehlende Bestätigungen für Geldspenden werden dabei ausgestellt.",
    )  # fmt: skip
    mit_belegen = forms.BooleanField(
        label="Hochgeladene Belege beilegen (z. B. aus WISO MeinVerein)", required=False,
        initial=False,
        help_text="Nur anhaken, wenn Sie Belege aus einem anderen Programm mitschicken wollen, "
        "statt sie dort zu versenden. Sonst genügen die Bestätigungen aus bintafeln – mit beiden "
        "Haken kann ein Spender bei von Hand hochgeladenen Belegen zwei Bescheinigungen bekommen.",
    )  # fmt: skip
    beidseitig = forms.BooleanField(
        label="Für beidseitigen Druck: jedes Schreiben beginnt auf einem neuen Blatt",
        required=False,
        help_text="Fügt im PDF Leerseiten ein, damit beim beidseitigen Drucken keine "
        "Bescheinigung auf der Rückseite des Briefs landet und kein Brief auf der Rückseite "
        "des vorigen Spenders. Für einseitigen Druck ohne Haken lassen.",
    )
    mail = forms.BooleanField(
        label="Spender mit E-Mail-Einwilligung per E-Mail anschreiben (Anlagen als PDF)",
        required=False, help_text="Die übrigen bekommen einen Brief.",
    )  # fmt: skip

    def __init__(self, *args, jahre=(), **kwargs):
        from apps.serienbriefe.models import Vorlage
        from apps.spenden.dank import ARTEN

        super().__init__(*args, **kwargs)
        self.fields["vorlage"].queryset = Vorlage.objects.all()
        self.fields["jahr"].choices = [(j, j) for j in jahre]
        self.fields["art"].choices = ARTEN
        from apps.spenden.models import SpendenEinstellungen

        if not SpendenEinstellungen.laden().belege_hochladen:
            del self.fields["mit_belegen"]


class UnterschriftForm(forms.Form):
    """Die eigene Unterschrift des angemeldeten Kontos (ADR 0130)."""

    name_funktion = forms.CharField(
        label="Name und Funktion", max_length=200,
        help_text="Steht in der Liste „Ausgestellt“ bei den Bestätigungen, die Sie unterschreiben, "
        "z. B. „Erika Muster, Kassenwartin“.",
    )  # fmt: skip
    bild = forms.FileField(
        label="Bild der Unterschrift (PNG oder JPG)",
        required=False,
        widget=forms.ClearableFileInput(attrs={"accept": "image/png,image/jpeg,image/webp"}),
        help_text="Am besten auf weißem Papier unterschreiben, fotografieren oder einscannen und "
        "eng zuschneiden. Leer lassen, um das hinterlegte Bild zu behalten.",
    )

    def __init__(self, *args, vorhanden=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.vorhanden = vorhanden

    def clean(self):
        daten = super().clean()
        text = (daten.get("spender") or "").strip()
        gewaehlt = daten.get("adresse")
        if gewaehlt and text == spender.bezeichnung(gewaehlt).strip():
            adresse = gewaehlt  # unverändert, wie vorbelegt
        elif text:
            adresse, fehler = spender.finden(text)
            if fehler:
                self.add_error("spender", fehler)
            elif adresse is None:
                self.neuer_spender = spender.neue_adresse(text)
                if not (self.neuer_spender.nachname or self.neuer_spender.organisation):
                    self.add_error("spender", "Bitte einen Namen eingeben.")
                    self.neuer_spender = None
        else:
            adresse = gewaehlt if "spender" not in self.data else None
        if text or "spender" in self.data:
            daten["adresse"] = adresse if not self.neuer_spender else None
            if adresse is not None:
                self.instance.adresse = adresse
        if not daten.get("bild") and not self.vorhanden:
            self.add_error("bild", "Bitte ein Bild Ihrer Unterschrift hochladen.")
        return daten


class SpenderAdresseForm(forms.ModelForm):
    """Die Angaben des Spenders, die auf der Zuwendungsbestätigung stehen – direkt auf der Seite
    der Spende. Alles Weitere bleibt im Adressbuch."""

    anrede = forms.ChoiceField(label="Anrede", required=False)

    class Meta:
        model = Adresse
        fields = ["anrede", "vorname", "nachname", "organisation", "strasse", "plz", "ort",
                  "email"]  # fmt: skip

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["anrede"].choices = mit_vorhandenem(ANREDEN_ADRESSE, self.instance.anrede)
        weg = (("anrede", "vorname", "nachname")
               if self.instance.art == Adresse.Art.ORGANISATION else ("organisation",))  # fmt: skip
        for feld in weg:
            del self.fields[feld]
        self.fields["email"].help_text = "Für den Versand der Zuwendungsbestätigung per E-Mail."

    def clean_email(self):
        from apps.adressen.forms import email_pruefen

        # die E-Mail eines Anmelde-Kontos ändert man im Adressbuch, nicht nebenbei bei der Spende
        return email_pruefen(self, False)

    def clean(self):
        daten = super().clean()
        text = (daten.get("spender") or "").strip()
        gewaehlt = daten.get("adresse")
        if gewaehlt and text == spender.bezeichnung(gewaehlt).strip():
            adresse = gewaehlt  # unverändert, wie vorbelegt
        elif text:
            adresse, fehler = spender.finden(text)
            if fehler:
                self.add_error("spender", fehler)
            elif adresse is None:
                self.neuer_spender = spender.neue_adresse(text)
                if not (self.neuer_spender.nachname or self.neuer_spender.organisation):
                    self.add_error("spender", "Bitte einen Namen eingeben.")
                    self.neuer_spender = None
        else:
            adresse = gewaehlt if "spender" not in self.data else None
        if text or "spender" in self.data:
            daten["adresse"] = adresse if not self.neuer_spender else None
            if adresse is not None:
                self.instance.adresse = adresse
        if not (daten.get("nachname") or daten.get("organisation")):
            raise forms.ValidationError("Bitte einen Namen eintragen.")
        return daten
