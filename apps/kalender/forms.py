import datetime as dt

from django import forms
from django.contrib.auth.models import Group
from django.utils import timezone

from apps.core import geheimnis
from apps.kalender import termine
from apps.kalender.models import Kalender, Termin
from apps.konten.forms import DatumEingabe

ZEIT = forms.TimeInput(attrs={"type": "time"}, format="%H:%M")


class KalenderForm(forms.ModelForm):
    passwort = forms.CharField(
        label="Passwort (CalDAV)", required=False, strip=False,
        widget=forms.PasswordInput(render_value=False, attrs={"autocomplete": "new-password"}),
        help_text="Leer lassen, um das gespeicherte zu behalten. Bei GMX mit Zwei-Faktor-"
        "Anmeldung ein eigenes App-Passwort anlegen.",
    )  # fmt: skip
    caldav_adresse = forms.URLField(
        label=Kalender._meta.get_field("caldav_adresse").verbose_name, required=False,
        max_length=500, assume_scheme="https",
        help_text=Kalender._meta.get_field("caldav_adresse").help_text,
        widget=forms.URLInput(attrs={"data-autosave-spaet": ""}),
    )  # fmt: skip

    class Meta:
        model = Kalender
        fields = ["name", "farbe", "sehen", "eintragen", "caldav_adresse", "caldav_benutzer",
                  "schreiben"]  # fmt: skip
        widgets = {"sehen": forms.CheckboxSelectMultiple, "eintragen": forms.CheckboxSelectMultiple,
                   "caldav_benutzer": forms.TextInput(attrs={"autocomplete": "off"})}  # fmt: skip

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        rollen = Group.objects.order_by("name")
        self.fields["sehen"].queryset = rollen
        self.fields["eintragen"].queryset = rollen
        if self.instance.caldav_passwort:
            self.fields["passwort"].help_text = (
                "Ein Passwort ist gespeichert. " + self.fields["passwort"].help_text
            )

    def clean_caldav_adresse(self):
        from apps.kalender import caldav

        adresse = self.cleaned_data["caldav_adresse"].strip()
        if adresse:
            try:
                caldav.pruefen(adresse)
            except caldav.CalDavFehler as fehler:
                raise forms.ValidationError(str(fehler)) from fehler
        return adresse

    def save(self, commit=True):
        kalender = super().save(commit=False)
        if self.cleaned_data.get("passwort"):
            kalender.caldav_passwort = geheimnis.verschluesseln(self.cleaned_data["passwort"])
        if not kalender.caldav_adresse:
            kalender.caldav_benutzer, kalender.caldav_passwort, kalender.schreiben = "", "", False
        if commit:
            kalender.save()
            self.save_m2m()
        return kalender


class SuchenForm(forms.Form):
    server = forms.CharField(
        label="Server", initial="https://caldav.gmx.net",
        help_text="GMX: https://caldav.gmx.net · Nextcloud: die Adresse der Nextcloud, z. B. "
        "https://cloud.example.org · weitere Anbieter im Handbuch",
    )  # fmt: skip
    benutzer = forms.CharField(
        label="Benutzername", help_text="GMX: die E-Mail-Adresse · Nextcloud: der Anmeldename"
    )
    passwort = forms.CharField(label="Passwort", strip=False, widget=forms.PasswordInput)


class TerminForm(forms.ModelForm):
    tag = forms.DateField(label="Tag", widget=DatumEingabe)
    von = forms.TimeField(label="Von", required=False, widget=ZEIT)
    bis_tag = forms.DateField(label="Bis Tag", required=False, widget=DatumEingabe,
                              help_text="Nur bei mehrtägigen Terminen.")  # fmt: skip
    bis = forms.TimeField(label="Bis", required=False, widget=ZEIT)
    wiederholen = forms.ChoiceField(label="Wiederholen", choices=termine.WIEDERHOLUNGEN,
                                    required=False)  # fmt: skip
    wiederholen_bis = forms.DateField(
        label="Wiederholen bis", required=False, widget=DatumEingabe, help_text="Leer: ohne Ende."
    )

    class Meta:
        model = Termin
        fields = ["kalender", "titel", "ganztags", "ort", "beschreibung"]
        widgets = {"beschreibung": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, kalender=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["kalender"].queryset = Kalender.objects.filter(pk__in=[k.pk for k in kalender])
        self.fields["kalender"].empty_label = None
        t = self.instance
        if t.pk:
            beginn, ende = timezone.localtime(t.beginn), timezone.localtime(t.ende)
            if t.ganztags:
                ende -= dt.timedelta(days=1)
            self.initial.update(tag=beginn.date(), von=None if t.ganztags else beginn.time(),
                                bis=None if t.ganztags else ende.time())  # fmt: skip
            if ende.date() != beginn.date():
                self.initial["bis_tag"] = ende.date()
            art, bis = termine.einfache_wiederholung(t.wiederholung) or ("", None)
            self.initial.update(wiederholen=art, wiederholen_bis=bis)
            self.fields["kalender"].disabled = True  # verschieben in einen anderen Kalender: nein

    def clean(self):
        daten = super().clean()
        tag, von, bis = daten.get("tag"), daten.get("von"), daten.get("bis")
        if not tag:
            return daten
        bis_tag = daten.get("bis_tag") or tag
        if bis_tag < tag:
            self.add_error("bis_tag", "Das Ende liegt vor dem Beginn.")
            return daten
        if daten.get("ganztags"):
            beginn = timezone.make_aware(dt.datetime.combine(tag, dt.time()))
            ende = timezone.make_aware(dt.datetime.combine(bis_tag + dt.timedelta(days=1),
                                                           dt.time()))  # fmt: skip
        else:
            if not von:
                self.add_error("von", "Bitte eine Uhrzeit angeben oder „Ganztägig“ ankreuzen.")
                return daten
            beginn = timezone.make_aware(dt.datetime.combine(tag, von))
            ende = (
                timezone.make_aware(dt.datetime.combine(bis_tag, bis))
                if bis
                else (beginn + dt.timedelta(hours=1))
            )
            if ende < beginn:
                self.add_error("bis", "Das Ende liegt vor dem Beginn.")
                return daten
        wbis = daten.get("wiederholen_bis")
        if wbis and wbis < tag:
            self.add_error("wiederholen_bis", "Das liegt vor dem ersten Termin.")
        daten["beginn"], daten["ende"] = beginn, ende
        return daten

    def save(self, commit=True):
        t = super().save(commit=False)
        d = self.cleaned_data
        t.beginn, t.ende = d["beginn"], d["ende"]
        t.wiederholung = termine.regel(d.get("wiederholen") or "", d.get("wiederholen_bis"),
                                       t.ganztags)  # fmt: skip
        return t
