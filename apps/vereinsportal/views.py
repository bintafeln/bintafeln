from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db.models import Count, Q
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.konten import rollen
from apps.konten.views import nicht_in_demo
from apps.spenden.models import Spende
from apps.vereinsportal import abruf as portal
from apps.vereinsportal import einlesen, kontakte
from apps.vereinsportal.forms import (
    AbrufForm,
    EinstellungenForm,
    FinanzexportForm,
    KontaktlisteForm,
    SpenderlisteForm,
    ZugangForm,
)
from apps.vereinsportal.models import Kontakt, PortalEinstellungen, Zugang

nutzen = rollen.recht_erforderlich("vereinsportal.nutzen")
abrufen = rollen.recht_erforderlich("vereinsportal.abruf")


def _finanzexport(request, datei) -> None:
    if datei.name.lower().endswith(".xlsx"):
        e = einlesen.uebersicht_einlesen(datei.read())
    else:
        e = einlesen.finanzexport_einlesen(datei, request.user.get_username())
    messages.success(request, einlesen.bericht(e))


def _spenderliste(request, datei) -> None:
    anzahl, ohne_mail = einlesen.spenderliste_einlesen(datei.read())
    messages.success(request, portal.spenderliste_bericht(anzahl, ohne_mail))


@never_cache
@require_POST
@rollen.recht_erforderlich("adressen.importieren")
def kontaktliste(request):
    """Die Kontaktliste aus WISO MeinVerein umschreiben und dem Abgleich des Adressbuchs
    übergeben (ADR 0191). Gespeichert wird erst dort, nach dem Ansehen."""
    from apps.datenimport import zuordnung
    from apps.datenimport.models import ImportSitzung
    from apps.datenimport.ziele import ZIELE

    if not rollen.hat_recht(request.user, "vereinsportal.nutzen"):
        raise PermissionDenied
    form = KontaktlisteForm(request.POST, request.FILES)
    if not form.is_valid():
        messages.error(request, "Bitte eine Datei wählen.")
        return redirect("vereinsportal:start")
    datei = form.cleaned_data["kontaktliste"]
    try:
        zeilen = kontakte.umschreiben(datei.read())
    except einlesen.EinleseFehler as fehler:
        messages.error(request, str(fehler))
        return redirect("vereinsportal:start")
    ziel = ZIELE["adressen"]
    art = ziel.arten()[0]
    sitzung = ImportSitzung.objects.create(
        benutzer=request.user, ziel=ziel.kennung, dateien=[datei.name],
        tabellen=[{
            "name": f"{datei.name} › Kontakte", "zeilen": zeilen, "kopf": 0, "aus": False,
            "art": art.schluessel, "vorlage": "",
            "hinweise": ["Kontaktliste aus WISO MeinVerein, in die Spalten des Adressbuchs "
                         "umgeschrieben."],
            "zuordnung": zuordnung.vorschlagen(zeilen[0], art, None),
        }],
    )  # fmt: skip
    return redirect("datenimport:zuordnen", pk=sitzung.pk)


def stand_je_jahr() -> list[dict]:
    """Was aus WISO MeinVerein im Spendenpool liegt: je Jahr Anzahl, dort schon versendet und
    noch offen."""
    V = Spende.Fremdbeleg.VERSENDET
    zeilen = (Spende.objects.filter(fremdbeleg__in=einlesen.FREMD)
              .values("datum__year").order_by("-datum__year")
              .annotate(anzahl=Count("pk"), versendet=Count("pk", filter=Q(fremdbeleg=V)),
                        spender=Count("adresse", distinct=True)))  # fmt: skip
    return [{"jahr": z["datum__year"], "anzahl": z["anzahl"], "versendet": z["versendet"],
             "offen": z["anzahl"] - z["versendet"], "spender": z["spender"]}
            for z in zeilen]  # fmt: skip


@never_cache
@rollen.recht_erforderlich("vereinsportal.nutzen", "vereinsportal.abruf")
def start(request):
    """Die eine Seite zu WISO MeinVerein: automatisch abrufen (Recht „abruf“) oder von Hand
    hochladen (Recht „nutzen“); die Spenden selbst stehen in der Spendenliste."""
    darf_hochladen = rollen.hat_recht(request.user, "vereinsportal.nutzen")
    if request.method == "POST":
        if not darf_hochladen:
            raise PermissionDenied
        formulare = {"finanzexport": (FinanzexportForm, _finanzexport),
                     "spenderliste": (SpenderlisteForm, _spenderliste)}  # fmt: skip
        feld = "spenderliste" if "spenderliste" in request.FILES else "finanzexport"
        klasse, einlesen_mit = formulare[feld]
        form = klasse(request.POST, request.FILES)
        if form.is_valid():
            try:
                einlesen_mit(request, form.cleaned_data[feld])
            except einlesen.EinleseFehler as fehler:
                messages.error(request, str(fehler))
        else:
            messages.error(request, "Bitte eine Datei wählen.")
        return redirect("vereinsportal:start")
    return render(request, "vereinsportal/start.html", {
        "jahre": stand_je_jahr(), "kontakte": Kontakt.objects.count(),
        "finanzexport": FinanzexportForm(), "spenderliste": SpenderlisteForm(),
        "kontaktliste": KontaktlisteForm(),
        "darf_kontakte": darf_hochladen and rollen.hat_recht(request.user,
                                                             "adressen.importieren"),
        "abruf_verfuegbar": portal.verfuegbar(), "darf_hochladen": darf_hochladen,
        "darf_abrufen": rollen.hat_recht(request.user, "vereinsportal.abruf"),
    })  # fmt: skip


@never_cache
@nutzen
def einstellungen(request):
    form = EinstellungenForm(request.POST or None, instance=PortalEinstellungen.laden())
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Gespeichert.")
        return redirect("vereinsportal:einstellungen")
    return render(request, "vereinsportal/einstellungen.html", {
        "form": form, "abruf_verfuegbar": portal.verfuegbar(),
    })  # fmt: skip


# --- Automatischer Abruf (ADR 0127, 0129) ------------------------------------------------------


def _abruf_stand(request, s=None):
    s = s or portal.stand()
    portal.abgleichen(s)
    laufender = portal.laufender()
    return render(request, "vereinsportal/_abruf_stand.html", {
        "s": s, "aktiv": s["stand"] in portal.AKTIV, "laufender": laufender,
        "meiner": bool(laufender and laufender.benutzer_id == request.user.pk),
        "historie": portal.historie(alle="alle" in request.GET),
    })  # fmt: skip


@never_cache
@abrufen
def abruf(request):
    """Abruf mit den eigenen Zugangsdaten starten; Stand und Historie sehen alle mit dem Recht."""
    if not portal.verfuegbar():
        return render(request, "vereinsportal/abruf.html", {"verfuegbar": False})
    heute = timezone.localdate()
    form = AbrufForm(request.POST or None, initial={"von": heute.replace(day=1), "bis": heute})
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            _abruf_starten(request, d)
        except portal.AbrufFehler as fehler:
            messages.error(request, str(fehler))
        return redirect("vereinsportal:abruf")
    s = portal.stand()
    portal.abgleichen(s)
    laufender = portal.laufender()
    return render(request, "vereinsportal/abruf.html", {
        "verfuegbar": True, "form": form, "s": s, "aktiv": s["stand"] in portal.AKTIV,
        "laufender": laufender,
        "meiner": bool(laufender and laufender.benutzer_id == request.user.pk),
        "adressen": PortalEinstellungen.laden().adressen_eingerichtet,
        "zugang": portal.zugang(request.user),
        "historie": portal.historie(alle="alle" in request.GET),
    })  # fmt: skip


@nicht_in_demo
def _abruf_starten(request, d):
    portal.starten(request.user, d["von"], d["bis"], d["mit_liste"])


@never_cache
@abrufen
def zugang(request):
    """Die eigenen Zugangsdaten zu WISO MeinVerein: Jedes Konto sieht und ändert nur seine."""
    eigener = Zugang.objects.filter(benutzer=request.user).first()
    if request.method == "POST" and "loeschen" in request.POST:
        _zugang_loeschen(request, eigener)
        return redirect(reverse("konten:mein_konto") + "#zugang-wiso")
    form = ZugangForm(request.POST or None, instance=eigener or Zugang(benutzer=request.user))
    if request.method == "POST" and form.is_valid():
        _zugang_speichern(request, form)
        return redirect(reverse("konten:mein_konto") + "#zugang-wiso")
    return render(request, "vereinsportal/zugang.html", {"form": form, "eigener": eigener})


@nicht_in_demo
def _zugang_speichern(request, form):
    form.save()
    messages.success(request, "Ihre Zugangsdaten sind gespeichert.")


@nicht_in_demo
def _zugang_loeschen(request, eigener):
    if eigener:
        eigener.delete()  # Geheimnis: endgültig, nicht in den Papierkorb
    messages.success(request, "Ihre Zugangsdaten sind gelöscht.")


@never_cache
@abrufen
def abruf_stand(request):
    """Der Stand zum Nachladen; POST reicht den 2FA-Code weiter, bricht ab oder liest ein."""
    if request.method == "POST":
        aktion = request.POST.get("aktion")
        try:
            if aktion == "code":
                portal.code_senden(request.user, request.POST.get("code") or "")
            elif aktion == "abbrechen":
                portal.abbrechen()
            elif aktion == "verwerfen":
                portal.verwerfen()
            elif aktion == "einlesen":
                for gelungen, text in portal.uebernehmen(request.user.get_username()):
                    (messages.success if gelungen else messages.error)(request, text)
        except portal.AbrufFehler as fehler:
            messages.error(request, str(fehler))
    return _abruf_stand(request)
