"""Formulare für den DATEV-Export (ADR 0242)."""

import datetime as dt

from django import forms

from apps.bank import datev, datev_konten
from apps.bank.models import Bankkonto, DatevEinstellungen, Kategorie
from apps.core.auswahl import SPHAEREN
from apps.konten.forms import DatumEingabe

KONTEN_FELDER = ["konto_spenden", "konto_dauerspenden", "konto_beitraege", "konto_geldtransit",
                 "konto_ungeklaert", "konto_abrechnung_ein", "konto_abrechnung_aus"]  # fmt: skip


def _konto_pruefen(wert: str, laenge: int) -> str:
    wert = "".join(wert.split())
    if wert and not datev.konto_gueltig(wert, laenge):
        raise forms.ValidationError(f"Nur Ziffern, höchstens {laenge} Stellen.")
    return wert


class DatevEinstellungenForm(forms.ModelForm):
    class Meta:
        model = DatevEinstellungen
        fields = ["berater", "mandant", "kontenrahmen", "sachkontenlaenge", "wj_beginn",
                  *KONTEN_FELDER, "sphaere_abrechnung", "kost_ideell", "kost_vermoegen",
                  "kost_zweck", "kost_wirtschaft"]  # fmt: skip
        widgets = {"berater": forms.TextInput(attrs={"inputmode": "numeric"}),
                   "mandant": forms.TextInput(attrs={"inputmode": "numeric"})}  # fmt: skip
        help_texts = {
            "berater": "Die Nummer Ihres Steuerbüros bei DATEV, 4 bis 7 Ziffern. Steht oft auf "
            "Schreiben des Steuerbüros; sonst dort nachfragen.",
            "mandant": "Die Nummer, unter der das Steuerbüro den Verein führt, 1 bis 5 Ziffern.",
            "kontenrahmen": "Die Liste der Kontonummern, mit der das Steuerbüro bucht. Viele "
            "Vereine haben SKR 03 oder SKR 04; Vereins-Kontenrahmen sind SKR 49 (bis 2024) und "
            "SKR 42 (ab 2025). Nach dem Kontenrahmen richten sich die Vorschläge unten.",
            "sachkontenlaenge": "Wie viele Stellen eine Kontonummer hat, meist 4 (z. B. 1000). "
            "Nur ändern, wenn das Steuerbüro es sagt.",
            "wj_beginn": "Bei den meisten Vereinen Januar. Eine Exportdatei reicht höchstens über "
            "ein Geschäftsjahr.",
            "konto_spenden": "Hierhin gehen alle Umsätze, die unter „Kontoumsätze“ als Spende "
            "übernommen sind – unabhängig von einer Kategorie. Sphäre: immer ideeller Bereich.",
            "konto_dauerspenden": "Für die Sammellastschriften der Spenden-Abos (Dauerspenden). "
            "Leer = sie gehen auf das Konto für Geldspenden.",
            "konto_beitraege": "Für Zahlungen, die als Mitgliedsbeitrag übernommen sind. Leer = "
            "sie gehen auf das Konto für Geldspenden.",
            "konto_geldtransit": "Für Geld zwischen eigenen Konten, z. B. Bargeld aus der Kasse "
            "zur Bank: Abgang aus der Kasse und Zugang auf der Bank laufen über dieses Konto und "
            "heben sich dort auf.",
            "konto_ungeklaert": "Für alles, was sonst kein Gegenkonto hat (keine Kategorie oder "
            "Kategorie ohne DATEV-Konto). Das Steuerbüro bucht es dann selbst um. Leer = solche "
            "Buchungen halten den Export an, bis sie zugeordnet sind.",
            "konto_abrechnung_ein": "Die Bareinnahmen der Ausgabestellen (Beiträge der Kunden, "
            "Einzahlungen auf Kundenkonten) aus den Abrechnungen, die in eine Kasse gebucht sind.",
            "konto_abrechnung_aus": "Für die Ausgaben aus den Abrechnungen, wenn unten für die "
            "Art der Ausgabe kein eigenes Konto eingetragen ist.",
            "sphaere_abrechnung": "Zu welchem Bereich die Abrechnungen der Ausgabestellen zählen "
            "– das entscheidet der Verein mit dem Steuerbüro (oft Zweckbetrieb).",
            "kost_ideell": "Nummer der Kostenstelle, die das Steuerbüro für diese Sphäre nutzt. "
            "Leer = diese Sphäre geht nicht mit.",
            "kost_vermoegen": "Wie oben, für die Vermögensverwaltung (z. B. Zinsen, Miete).",
            "kost_zweck": "Wie oben, für den Zweckbetrieb.",
            "kost_wirtschaft": "Wie oben, für den wirtschaftlichen Geschäftsbetrieb (z. B. "
            "Verkauf, Werbung).",
        }  # fmt: skip

    ABSCHNITTE = [
        (
            "Vom Steuerbüro",
            "Diese fünf Angaben nennt Ihnen das Steuerbüro. Ohne Berater- und "
            "Mandantennummer entsteht keine Datei.",
            ["berater", "mandant", "kontenrahmen", "sachkontenlaenge", "wj_beginn"],
        ),
        (
            "Feste Gegenkonten",
            "Jede Buchung hat zwei Seiten: das Konto, auf dem das Geld liegt "
            "(Kasse, Bank – das steht weiter unten je Konto), und das Gegenkonto, das sagt, "
            "wofür es war. Für diese Fälle gilt das Gegenkonto immer, egal welche Kategorie "
            "der Umsatz hat.",
            [
                "konto_spenden",
                "konto_dauerspenden",
                "konto_beitraege",
                "konto_geldtransit",
                "konto_ungeklaert",
            ],
        ),
        (
            "Abrechnungen der Ausgabestellen",
            "Sie gehen nicht als Summe an DATEV, sondern einzeln: "
            "die Einnahmen und jede Ausgabe für sich.",
            ["konto_abrechnung_ein", "konto_abrechnung_aus", "sphaere_abrechnung"],
        ),
        (
            "Sphären und Kostenstellen",
            "Ein gemeinnütziger Verein trennt seine Buchungen in vier "
            "Bereiche (Sphären). Welche Sphäre eine Buchung hat, steht unten an jeder Kategorie. "
            "An DATEV geht sie als Kostenstelle – dafür hier die Nummern eintragen, die das "
            "Steuerbüro verwendet. Bucht das Steuerbüro die Sphären über eigene Konten, bleiben "
            "diese Felder leer.",
            ["kost_ideell", "kost_vermoegen", "kost_zweck", "kost_wirtschaft"],
        ),
    ]

    @property
    def abschnitte(self):
        return [(titel, text, [self[f] for f in felder]) for titel, text, felder in self.ABSCHNITTE]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        v = datev.vorschlaege(self.instance)
        for feld, schluessel in (("konto_geldtransit", "geldtransit"),
                                 ("konto_ungeklaert", "ungeklaert")):  # fmt: skip
            if v.get(schluessel):
                self.fields[feld].widget.attrs["placeholder"] = f"z. B. {v[schluessel]}"
        konten_waehlen(self, KONTEN_FELDER, {f: getattr(self.instance, f) for f in KONTEN_FELDER})

    def clean_berater(self):
        wert = self.cleaned_data["berater"]
        if wert is not None and not 1001 <= wert <= 9999999:
            raise forms.ValidationError("Die Beraternummer hat 4 bis 7 Ziffern (ab 1001).")
        return wert

    def clean_mandant(self):
        wert = self.cleaned_data["mandant"]
        if wert is not None and not 1 <= wert <= 99999:
            raise forms.ValidationError("Die Mandantennummer hat 1 bis 5 Ziffern.")
        return wert

    def clean_sachkontenlaenge(self):
        wert = self.cleaned_data["sachkontenlaenge"]
        if not 4 <= wert <= 8:
            raise forms.ValidationError("Bitte 4 bis 8.")
        return wert

    def clean(self):
        daten = super().clean()
        laenge = daten.get("sachkontenlaenge") or 4
        for feld in KONTEN_FELDER:
            try:
                daten[feld] = _konto_pruefen(daten.get(feld) or "", laenge)
            except forms.ValidationError as fehler:
                self.add_error(feld, fehler)
        return daten


def konten_waehlen(form: forms.Form, felder, werte: dict[str, str]) -> None:
    """Steht die Kontenliste in bintafeln (ADR 0243), werden die Kontofelder zu Auswahlmenüs
    („40401 Geldspenden“); sonst bleiben sie Eingabefelder."""
    if not datev_konten.vorhanden():
        return
    liste = datev_konten.auswahl()
    for feld in felder:
        wert = werte.get(feld) or ""
        wahl = liste if not wert or any(nr == wert for nr, _ in liste) \
            else datev_konten.auswahl(wert)  # fmt: skip
        form.fields[feld].widget = forms.Select(choices=[("", "– keins –"), *wahl])


def ausgabe_arten() -> list[str]:
    """Arten der Ausgaben aus den Abrechnungen: die eingestellten und die schon benutzten."""
    from apps.core import module

    if not module.aktiv("abrechnung"):
        return []
    from apps.abrechnung.models import AbrechnungEinstellungen, Posten

    arten = list(AbrechnungEinstellungen.laden().arten or [])
    for art in Posten.objects.values_list("art", flat=True).distinct().order_by("art"):
        if art and art not in arten:
            arten.append(art)
    return arten


class DatevZuordnungForm(forms.Form):
    """DATEV-Konto je Konto der Tafel, Gegenkonto und Sphäre je Kategorie und je Art der
    Ausgaben der Ausgabestellen – alles auf einer Seite."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.laenge = DatevEinstellungen.laden().sachkontenlaenge
        self.konten, self.kategorien, self.arten = [], [], []
        for k in Bankkonto.objects.order_by("zugang", "bezeichnung", "pk"):
            name = f"konto_{k.pk}"
            self.fields[name] = forms.CharField(label=str(k), required=False, max_length=8,
                                                initial=k.datev_konto)  # fmt: skip
            self.konten.append((k, name))
        for k in Kategorie.objects.select_related("ober").order_by("reihenfolge", "name"):
            name = f"kat_{k.pk}"
            self.fields[name] = forms.CharField(label=k.voll, required=False, max_length=8,
                                                initial=k.datev_konto)  # fmt: skip
            self.fields[f"sph_{k.pk}"] = forms.ChoiceField(
                label=f"Sphäre {k.voll}", required=False, initial=k.sphaere,
                choices=[("", "wie übergeordnet" if k.ober_id else "– keine –"), *SPHAEREN[1:]],
            )  # fmt: skip
            self.kategorien.append((k, name, f"sph_{k.pk}"))
        gespeichert = DatevEinstellungen.laden().art_konten
        for i, art in enumerate(ausgabe_arten()):
            name = f"art_{i}"
            self.fields[name] = forms.CharField(label=art, required=False, max_length=8,
                                                initial=gespeichert.get(art, ""))  # fmt: skip
            self.arten.append((art, name))
        for feld in self.fields.values():
            if isinstance(feld, forms.CharField):
                feld.widget.attrs.update({"inputmode": "numeric", "size": 8})
        konten_waehlen(self, [n for n in self.fields if n.startswith(("konto_", "kat_", "art_"))],
                       {n: f.initial for n, f in self.fields.items()})  # fmt: skip

    @property
    def konten_zeilen(self):
        return [(k, self[name]) for k, name in self.konten]

    @property
    def kategorien_zeilen(self):
        return [(k, self[name], self[sph]) for k, name, sph in self.kategorien]

    @property
    def arten_zeilen(self):
        return [(art, self[name]) for art, name in self.arten]

    def clean(self):
        daten = super().clean()
        for name in self.fields:
            if name.startswith(("konto_", "kat_", "art_")):
                try:
                    daten[name] = _konto_pruefen(daten.get(name) or "", self.laenge)
                except forms.ValidationError as fehler:
                    self.add_error(name, fehler)
        return daten

    def speichern(self):
        d = self.cleaned_data
        for k, name in self.konten:
            if k.datev_konto != d[name]:
                k.datev_konto = d[name]
                k.save(update_fields=["datev_konto"])
        for k, name, sph in self.kategorien:
            if (k.datev_konto, k.sphaere) != (d[name], d[sph]):
                k.datev_konto, k.sphaere = d[name], d[sph]
                k.save(update_fields=["datev_konto", "sphaere"])
        e = DatevEinstellungen.laden()
        arten = {**e.art_konten}
        for art, name in self.arten:
            if d[name]:
                arten[art] = d[name]
            else:
                arten.pop(art, None)
        if arten != e.art_konten:
            e.art_konten = arten
            e.save(update_fields=["art_konten"])


def _letzter_monat() -> tuple[dt.date, dt.date]:
    from django.utils import timezone

    erster = timezone.localdate().replace(day=1)
    bis = erster - dt.timedelta(days=1)
    return bis.replace(day=1), bis


class ZeitraumForm(forms.Form):
    von = forms.DateField(label="Von", widget=DatumEingabe())
    bis = forms.DateField(label="Bis", widget=DatumEingabe())

    def __init__(self, *args, **kwargs):
        von, bis = _letzter_monat()
        kwargs.setdefault("initial", {"von": von, "bis": bis})
        super().__init__(*args, **kwargs)
