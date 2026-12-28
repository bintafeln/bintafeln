import datetime as dt

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db.models import Q
from django.utils import timezone

from apps.core import geheimnis
from apps.core.auswahl import KALENDER_ANBIETER
from apps.core.forms import Mehrfachauswahl
from apps.kalender import caldav, termine
from apps.kalender.models import Kalender, Termin, Zugang
from apps.konten.forms import DatumEingabe

ZEIT = forms.TimeInput(attrs={"type": "time"}, format="%H:%M")


class KalenderForm(forms.ModelForm):
    """Name, Farbe und wer ihn sieht und einträgt. Der Zugang zum Server steht beim ``Zugang``."""

    mit_quellen = forms.MultipleChoiceField(
        label="Auch in diesem Kalender zeigen", required=False,
        widget=forms.CheckboxSelectMultiple,
        help_text="Diese Termine führt bintafeln selbst. Angehakt stehen sie nur in diesem "
        "Kalender, mit seiner Farbe – nicht mehr als eigene Zeile. Sehen kann sie, wer den "
        "Kalender sieht und die Termine auch sonst sehen darf. Liegt der Kalender bei einem "
        "Anbieter und darf bintafeln dorthin schreiben, stehen Termine wie die Neuanmeldungen "
        "der Warteliste nach einigen Minuten auch dort (Tag, Uhrzeit, Ort – keine Namen) und "
        "damit auf allen Geräten, die diesen Kalender zeigen.",
    )  # fmt: skip

    class Meta:
        model = Kalender
        fields = ["name", "farbe", "zeigen", "schreiben", "sehen", "personen", "fuer_alle",
                  "fuer_mitglieder", "eintragen", "mail_erinnern"]  # fmt: skip
        widgets = {"sehen": forms.CheckboxSelectMultiple, "eintragen": forms.CheckboxSelectMultiple,
                   "personen": Mehrfachauswahl}  # fmt: skip

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        rollen = Group.objects.order_by("name")
        self.fields["sehen"].queryset = rollen
        self.fields["sehen"].help_text = (
            "Rollen, die den Kalender sehen. Ist hier und bei den Personen nichts gewählt und "
            "nichts angekreuzt: alle mit dem Recht „Kalender sehen“.")  # fmt: skip
        self.fields["eintragen"].queryset = rollen
        # Mitarbeitende mit Konto, keine Konten der Ausgabestellen; gewählte bleiben wählbar
        gewaehlt = self.instance.personen.all() if self.instance.pk else []
        personen = get_user_model().objects.filter(
            Q(is_active=True, stelle__isnull=True) | Q(pk__in=[p.pk for p in gewaehlt])
        )
        self.fields["personen"].queryset = personen.order_by("last_name", "first_name", "username")
        self.fields["personen"].label_from_instance = lambda b: b.get_full_name() or b.username
        if not self.instance.zugang_id:  # nur in bintafeln: kein Server
            del self.fields["zeigen"], self.fields["schreiben"]
        from apps.kalender import termine

        wahl = [(k, f"Termine aus „{titel}“") for k, titel in termine.modul_quellen()]
        if wahl:
            self.fields["mit_quellen"].choices = wahl
            self.fields["mit_quellen"].initial = [
                k for k in (self.instance.mit_quellen or []) if k in dict(wahl)]  # fmt: skip
        else:
            del self.fields["mit_quellen"]

    def save(self, commit=True):
        from apps.kalender import termine

        kalender = super().save(commit)
        if commit and "mit_quellen" in self.fields:
            termine.modul_zuordnen(kalender, self.cleaned_data.get("mit_quellen") or [])
        return kalender


ANBIETER = {a[0]: a for a in KALENDER_ANBIETER}


class ZugangForm(forms.ModelForm):
    """Ein Konto bei GMX, Nextcloud & Co. „Verbinden“ prüft es sofort (``views.zugang``)."""

    anbieter = forms.ChoiceField(
        label="Anbieter", choices=[(a[0], a[1]) for a in KALENDER_ANBIETER]
    )
    server = forms.CharField(
        label="Adresse des Servers", required=False, max_length=500,
        widget=forms.TextInput(attrs={"placeholder": "https://cloud.example.org"}),
        help_text="Nur bei Nextcloud und anderen Anbietern: die Adresse, unter der man sich "
        "anmeldet. bintafeln findet den Kalender-Einstieg selbst.",
    )  # fmt: skip
    passwort = forms.CharField(
        label="Passwort", required=False, strip=False,
        widget=forms.PasswordInput(render_value=False, attrs={"autocomplete": "new-password"}),
    )  # fmt: skip

    class Meta:
        model = Zugang
        fields = ["anbieter", "server", "benutzer"]
        widgets = {"benutzer": forms.TextInput(attrs={"autocomplete": "off"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        z = self.instance
        if z.pk:
            self.fields["passwort"].help_text = "Leer lassen, um das gespeicherte zu behalten."
            if ANBIETER.get(z.anbieter, ("",) * 3)[2]:
                self.initial["server"] = ""
        else:
            self.fields["passwort"].required = True
        self.fields["benutzer"].help_text = " · ".join(
            f"{a[1]}: {a[3]}" for a in KALENDER_ANBIETER if a[0] != "andere"
        )
        self.fields["passwort"].help_text = (self.fields["passwort"].help_text + " Mit "
            "Zwei-Faktor-Anmeldung ein App-Passwort nehmen, z. B. " + "; ".join(
                f"{a[1]}: {a[4]}" for a in KALENDER_ANBIETER if a[4]) + ".").strip()  # fmt: skip

    def clean(self):
        daten = super().clean()
        anbieter = ANBIETER.get(daten.get("anbieter"))
        if not anbieter:
            return daten
        server = anbieter[2] or (daten.get("server") or "").strip()
        if not server:
            self.add_error("server", "Bitte die Adresse des Servers angeben.")
            return daten
        if "://" not in server:
            server = f"https://{server}"
        try:
            daten["server"] = caldav.pruefen(server)
        except caldav.CalDavFehler as fehler:
            self.add_error("server" if not anbieter[2] else None, str(fehler))
        return daten

    def save(self, commit=True):
        zugang = super().save(commit=False)
        zugang.server = self.cleaned_data["server"]
        if self.cleaned_data.get("passwort"):
            zugang.passwort = geheimnis.verschluesseln(self.cleaned_data["passwort"])
        if commit:
            zugang.save()
        return zugang

    def passwort_klar(self) -> str:
        """Das Passwort für die Prüfung: neu eingegeben oder das gespeicherte."""
        return self.cleaned_data.get("passwort") or (
            geheimnis.entschluesseln(self.instance.passwort) or ""
        )


BEHALTEN = "behalten"


class TerminForm(forms.ModelForm):
    tag = forms.DateField(label="Tag", widget=DatumEingabe)
    von = forms.TimeField(label="Von", required=False, widget=ZEIT)
    # data-nicht-vor: der Kalender öffnet im Monat des Beginns, „Bis“ rückt mit „Tag“ mit
    bis_tag = forms.DateField(
        label="Bis Tag", required=False, help_text="Nur bei mehrtägigen Terminen.",
        widget=DatumEingabe(attrs={"data-nicht-vor": "id_tag"}),
    )  # fmt: skip
    bis = forms.TimeField(label="Bis", required=False, widget=ZEIT)
    wiederholen = forms.ChoiceField(label="Wiederholen", choices=termine.WIEDERHOLUNGEN,
                                    required=False)  # fmt: skip
    wiederholen_bis = forms.DateField(
        label="Wiederholen bis", required=False, widget=DatumEingabe, help_text="Leer: ohne Ende."
    )

    class Meta:
        model = Termin
        fields = ["kalender", "titel", "ganztags", "ort", "beschreibung", "erinnern"]
        widgets = {"beschreibung": forms.Textarea(attrs={"rows": 3})}
        help_texts = {"erinnern": "Alle, die den Kalender sehen, bekommen die Erinnerung in "
                      "bintafeln und aufs Handy (abschaltbar unter „Mein Konto“). Nur in Kalendern "
                      "von bintafeln, nicht bei GMX & Co."}  # fmt: skip

    def __init__(self, *args, kalender=(), **kwargs):
        super().__init__(*args, **kwargs)
        t = self.instance
        self.fields["kalender"].queryset = Kalender.objects.filter(pk__in=[k.pk for k in kalender])
        self.fields["kalender"].empty_label = None
        self.fields["kalender"].label_from_instance = lambda k: (
            f"{k.name} (nur für mich)" if k.besitzer_id else k.name
        )
        self.fields["erinnern"].choices = [("", "keine"), *self.fields["erinnern"].choices[1:]]
        if t.pk and t.kalender.ist_caldav:
            del self.fields["erinnern"]
        if t.pk:
            beginn, ende = timezone.localtime(t.beginn), timezone.localtime(t.ende)
            if t.ganztags:
                ende -= dt.timedelta(days=1)
            self.initial.update(tag=beginn.date(), von=None if t.ganztags else beginn.time(),
                                bis=None if t.ganztags else ende.time())  # fmt: skip
            if ende.date() != beginn.date():
                self.initial["bis_tag"] = ende.date()
            einfach = termine.einfache_wiederholung(t.wiederholung)
            if t.abweichung_von:
                # ein einzeln geänderter Termin einer Serie: bleibt in ihrem Kalender, ohne Regel
                del self.fields["wiederholen"], self.fields["wiederholen_bis"]
                self.fields["kalender"].disabled = True
            elif einfach is None:
                # besondere Regel aus dem Kalenderprogramm (z. B. „jeden 2. Dienstag“): bleibt,
                # solange niemand eine andere wählt
                self.fields["wiederholen"].choices = [
                    (BEHALTEN, "wie bisher (besondere Regel aus dem Kalenderprogramm)"),
                    *termine.WIEDERHOLUNGEN,
                ]
                self.initial.update(wiederholen=BEHALTEN)
            else:
                self.initial.update(wiederholen=einfach[0], wiederholen_bis=einfach[1])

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
        if not t.abweichung_von and d.get("wiederholen") != BEHALTEN:
            t.wiederholung = termine.regel(d.get("wiederholen") or "", d.get("wiederholen_bis"),
                                           t.ganztags)  # fmt: skip
        if t.kalender.ist_caldav:
            t.erinnern = None  # das Abbild des Servers trägt keine eigenen Erinnerungen
        return t
