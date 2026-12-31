"""Empfängerliste des Newsletters (ADR 0292): ansehen, einlesen, pflegen – und die öffentliche
Seite zum Abbestellen hinter dem Link in der Mail."""

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.core import listen, papierkorb
from apps.konten import rollen
from apps.newsletter import liste as regeln
from apps.newsletter.forms import EmpfaengerForm
from apps.newsletter.models import GRUPPEN, Empfaenger

verwalten = rollen.recht_erforderlich(regeln.RECHT)
SORT = {
    "email": ("email",),
    "name": ("name", "email"),
    "stand": ("stand", "email"),
    "seit": ("angelegt_am", "email"),
}


@never_cache
@verwalten
def liste(request):
    f = {
        "q": request.GET.get("q", "").strip(),
        "gruppe": request.GET.get("gruppe", ""),
        "stand": request.GET.get("stand", "an"),
    }
    zeilen = Empfaenger.objects.all()
    if f["q"]:
        zeilen = zeilen.filter(Q(email__icontains=f["q"]) | Q(name__icontains=f["q"]))
    if f["gruppe"] in dict(GRUPPEN):
        zeilen = zeilen.filter(**{f["gruppe"]: True})
    elif f["gruppe"] == "ohne":
        zeilen = zeilen.filter(**{g: False for g, _ in GRUPPEN})
    else:
        f["gruppe"] = ""
    if f["stand"] in Empfaenger.Stand.values:
        zeilen = zeilen.filter(stand=f["stand"])
    else:
        f["stand"] = "alle"
    zeilen, sort = listen.sortieren(zeilen, request.GET.get("sort"), SORT, "email")
    seite = Paginator(zeilen, 100).get_page(request.GET.get("seite"))
    zahlen = regeln.zahlen()
    return render(request, "newsletter/liste.html", {
        "anmelde_adresse": request.build_absolute_uri(reverse("newsletter:anmelden")),
        "seite": seite, "filter": f, "sort": sort, "gruppen": GRUPPEN, "zahlen": zahlen,
        "je_gruppe": [(titel, zahlen[g]) for g, titel in GRUPPEN],
    })  # fmt: skip


@never_cache
@verwalten
def empfaenger(request, pk=None):
    obj = get_object_or_404(Empfaenger, pk=pk) if pk else Empfaenger()
    form = EmpfaengerForm(request.POST or None, instance=obj)
    if request.method == "POST" and form.is_valid():
        obj = form.save()
        if pk:
            return redirect("newsletter:empfaenger", obj.pk)
        messages.success(request, f"„{obj}“ in die Liste aufgenommen.")
        return redirect("newsletter:liste")
    return render(request, "newsletter/empfaenger.html", {"form": form, "obj": obj if pk else None})


@require_POST
@verwalten
def stand(request, pk):
    """Von Hand abbestellen oder wieder anmelden."""
    obj = get_object_or_404(Empfaenger, pk=pk)
    if request.POST.get("stand") == "an":
        regeln.anmelden(obj)
        messages.success(request, f"„{obj}“ bekommt den Newsletter wieder.")
    else:
        regeln.abbestellen(obj, durch=str(request.user))
        messages.success(request, f"„{obj}“ bekommt keinen Newsletter mehr.")
    return redirect("newsletter:empfaenger", obj.pk)


@require_POST
@verwalten
def loeschen(request, pk):
    obj = get_object_or_404(Empfaenger, pk=pk)
    papierkorb.loeschen(request.user, "Newsletter-Empfänger", str(obj), obj, recht=regeln.RECHT)
    messages.success(request, f"„{obj}“ in den Papierkorb gelegt.")
    return redirect("newsletter:liste")


@never_cache
@verwalten
def einlesen(request):
    """Erst ansehen, dann eintragen: je Gruppe die Zahl der Adressen, die dazukämen."""
    if request.method == "POST":
        gewaehlt = [g for g in regeln.EINLESBAR if g in request.POST.getlist("gruppe")]
        if not gewaehlt:
            messages.error(request, "Bitte mindestens eine Gruppe anhaken.")
            return redirect("newsletter:einlesen")
        zahl = regeln.einlesen(gewaehlt)
        messages.success(
            request,
            f"{zahl['neu']} neue Adressen eingetragen, {zahl['dazu']} vorhandene haben eine "
            "weitere Gruppe bekommen. Wer abbestellt hat, bleibt abbestellt.",
        )
        return redirect("newsletter:liste")
    return render(request, "newsletter/einlesen.html", {"zeilen": regeln.vorschau()})


@never_cache
def abbestellen(request, marke):
    """Öffentliche Seite hinter dem Link „Newsletter abbestellen“: zeigt nur die Frage, keinen
    Namen. Abbestellt wird erst mit dem Knopf (POST) – Mailprogramme, die Links von selbst
    öffnen, lösen so nichts aus."""
    from apps.core.models import TafelEinstellungen

    obj = regeln.aus_marke(marke)
    if obj is None:
        raise Http404
    if request.method == "POST":
        regeln.abbestellen(obj)
        return redirect("newsletter:abbestellen", marke)
    return render(request, "newsletter/abbestellen.html", {
        "e": obj, "tafel": TafelEinstellungen.laden(),
    })  # fmt: skip


@never_cache
def anmelden(request):
    """Öffentliche Seite: E-Mail-Adresse eintragen, dann kommt eine Mail mit einem Link zum
    Bestätigen (ADR 0294). Die Antwort ist immer dieselbe – sie verrät nicht, ob die Adresse
    schon in der Liste steht."""
    from django.conf import settings

    from apps.core import besucher, mail, spiegel
    from apps.core.models import TafelEinstellungen
    from apps.newsletter import anmeldung
    from apps.newsletter.forms import AnmeldenForm

    form = AnmeldenForm(request.POST or None)
    stand, fehler = "", ""
    if request.method == "POST" and form.is_valid():
        if form.cleaned_data["website"]:  # ausgefüllte Falle: so tun, als sei alles gut
            stand = "gesendet"
        elif settings.DEMO:  # die Demo verschickt keine Mails an fremde Adressen
            fehler = "In der Demoversion nicht möglich."
        elif spiegel.aktiv():
            fehler = "Die Anmeldung ist gerade nicht möglich. Bitte versuchen Sie es später."
        else:
            try:
                d, basis = form.cleaned_data, request.build_absolute_uri("/")
                anmeldung.anfragen(d["email"], d["name"], besucher.ip(request), basis)
                stand = "gesendet"
            except anmeldung.Gedrosselt:
                fehler = ("Im Moment kommen zu viele Anmeldungen. Bitte versuchen Sie es in "
                          "einer Stunde noch einmal.")  # fmt: skip
            except mail.MailFehler:
                fehler = ("Die Bestätigungsmail ließ sich gerade nicht senden. Bitte versuchen "
                          "Sie es später noch einmal.")  # fmt: skip
    return render(request, "newsletter/anmelden.html", {
        "form": form, "stand": stand, "fehler": fehler, "tafel": TafelEinstellungen.laden(),
        "tage": anmeldung.GILT_TAGE,
    })  # fmt: skip


@never_cache
def bestaetigen(request, marke):
    """Seite hinter dem Link der Bestätigungsmail. Eingetragen wird erst mit dem Knopf (POST) –
    Mailprogramme, die Links von selbst öffnen, lösen nichts aus."""
    from apps.core.models import TafelEinstellungen
    from apps.newsletter import anmeldung

    daten = anmeldung.aus_marke(marke)
    fertig = False
    if daten and request.method == "POST":
        anmeldung.bestaetigen(*daten)
        fertig = True
    return render(request, "newsletter/bestaetigen.html", {
        "gueltig": bool(daten), "fertig": fertig, "tafel": TafelEinstellungen.laden(),
    }, status=200 if daten else 404)  # fmt: skip
