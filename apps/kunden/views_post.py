"""Post der Verwaltung an die Ausgabestellen (ADR 0142): schreiben, Postfach, Eule in der
Kopfzeile; Antworten der Ausgabestellen und Posteingang der Verwaltung (ADR 0216); „Post von
uns“ und „Post an uns“ (ADR 0226)."""

from urllib.parse import urlsplit

from django import forms
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.core.forms import Mehrfachauswahl
from apps.konten import rollen
from apps.kunden import an_verwaltung, eulenpost
from apps.kunden.models import Ausgabestelle, PostEmpfang, Rundschreiben, StellenNachricht


def _stelle(request):
    from apps.ausgabe.stelle import aktuelle

    return aktuelle(request.user)


class PostForm(forms.Form):
    stellen = forms.ModelMultipleChoiceField(
        Ausgabestelle.objects.none(), required=False, label="An",
        widget=Mehrfachauswahl(leer="alle Ausgabestellen"),
        help_text="Nichts angehakt = an alle Ausgabestellen.")  # fmt: skip
    betreff = forms.CharField(label="Betreff", max_length=200)
    text = forms.CharField(label="Nachricht", max_length=4000,
                           widget=forms.Textarea(attrs={"rows": 6}))  # fmt: skip
    wichtig = forms.BooleanField(
        label="Wichtig", required=False,
        help_text="Legt bei der Ausgabestelle zusätzlich einen Hinweis über die Seite, bis jemand "
        "ihn als gelesen bestätigt.")  # fmt: skip

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["stellen"].queryset = eulenpost.waehlbare_stellen()


@rollen.recht_erforderlich("kunden.nachrichten")
def schreiben(request):
    """Frühere Adresse „Post an Ausgabestellen“: alles steht jetzt auf „Post von uns“."""
    return redirect("kunden:postfach")


@require_POST
@rollen.recht_erforderlich("kunden.nachrichten")
def loeschen(request, pk):
    rundschreiben = get_object_or_404(Rundschreiben, pk=pk)
    eulenpost.loeschen(rundschreiben, request.user)
    messages.success(request, f"„{rundschreiben.betreff}“ gelöscht – bei allen Ausgabestellen. "
                     "Im Papierkorb lässt sie sich wiederherstellen.")  # fmt: skip
    return redirect("kunden:postfach")


def _filter_kontext(f, stellen=None) -> dict:
    return {"filter": f, "staende": eulenpost.STAENDE, "sortierungen": eulenpost.SORTIERUNGEN,
            "stellen": stellen or []}  # fmt: skip


@never_cache
@rollen.recht_erforderlich("einlass.nutzen", "kunden.nachrichten")
def postfach(request):
    """Eine Seite für die Post der Verwaltung (ADR 0226): Die Verwaltung schreibt hier und sieht
    alles, was sie geschrieben hat, mit Lesestand und Antworten („Post von uns“); eine
    Ausgabestelle sieht die Post an sie („Post der Verwaltung“). Beides mit Filter und
    Sortierung."""
    stelle = _stelle(request) if rollen.hat_recht(request.user, "einlass.nutzen") else None
    f = eulenpost.Filter.aus(request.GET)
    kontext = {"stelle": stelle, "antworten_auf": request.GET.get("antworten", "")}
    if not rollen.hat_recht(request.user, "kunden.nachrichten"):
        kontext.update(_filter_kontext(f), post=eulenpost.postfach(stelle, f))
        return render(request, "kunden/postfach.html", kontext)
    form = PostForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        stellen = list(form.cleaned_data["stellen"]) or list(eulenpost.waehlbare_stellen())
        if not stellen:
            form.add_error("stellen", "Es gibt keine aktive Ausgabestelle.")
        else:
            daten = form.cleaned_data
            eulenpost.schreiben(stellen, request.user, daten["betreff"], daten["text"],
                                daten["wichtig"])  # fmt: skip
            namen = ", ".join(s.name for s in stellen)
            messages.success(request, f"Die Eule ist unterwegs zu: {namen}.")
            return redirect("kunden:postfach")
    kontext.update(_filter_kontext(f, eulenpost.waehlbare_stellen()), form=form,
                   gesendet=eulenpost.gesendet(f, stelle=stelle))  # fmt: skip
    return render(request, "kunden/post_von_uns.html", kontext)


@require_POST
@rollen.recht_erforderlich("einlass.nutzen")
def antworten(request, pk):
    """Die Ausgabestelle antwortet auf eine Post der Verwaltung (ADR 0216)."""
    empfang = get_object_or_404(PostEmpfang.objects.filter(stelle=_stelle(request))
                                .select_related("rundschreiben", "stelle"), pk=pk)  # fmt: skip
    text = request.POST.get("text", "").strip()
    if not text:
        messages.error(request, "Bitte einen Text für die Antwort eintragen.")
        return redirect(f"{reverse('kunden:postfach')}?antworten={empfang.pk}#post-{empfang.pk}")
    basis = request.build_absolute_uri("/").rstrip("/")
    eulenpost.antworten(empfang, request.user, text, basis=basis)
    messages.success(request, "Antwort an die Verwaltung gesendet. Sie steht hier unter der Post.")
    return redirect(f"{reverse('kunden:postfach')}#post-{empfang.pk}")


@never_cache
@rollen.recht_erforderlich("kunden.nachrichten")
def eingang(request):
    """„Post an uns“ (früher Posteingang) der Verwaltung: alles, was Ausgabestellen ohne Kunden
    schreiben, und ihre Antworten auf Post der Verwaltung – offene oben, erledigte zum Nachlesen
    darunter."""
    if request.method == "POST":
        pk = request.POST.get("stellen_nachricht", "")
        n = get_object_or_404(StellenNachricht, pk=int(pk) if pk.isdigit() else 0)
        if antwort := request.POST.get("antwort", "").strip():
            an_verwaltung.antworten(n, antwort, request.user)
            messages.success(request, "Antwort an " + (n.stelle.name if n.stelle else
                             "die Ausgabestelle") + " gesendet, Nachricht erledigt.")  # fmt: skip
        else:
            an_verwaltung.umschalten(n, request.user)
        return redirect("kunden:post_eingang")
    offen, erledigt = an_verwaltung.eingang()
    return render(request, "kunden/post_eingang.html", {
        "offen": offen, "erledigt": erledigt, "tage": StellenNachricht.AUFBEWAHREN_TAGE,
    })  # fmt: skip


@never_cache
@rollen.recht_erforderlich("einlass.nutzen")
def kopf(request):
    """Die Eule in der Kopfzeile frisch (HTMX, jede Minute).

    „Gelesen“ im Hinweis führt zurück auf die Seite, auf der man gerade ist – nicht auf diese
    Adresse, die nur das Stück Kopfzeile liefert (das gäbe eine fast leere, weiße Seite).
    """
    return render(request, "kunden/_eulenpost.html", {
        "eulenpost": eulenpost.stand(_stelle(request)),
        "eulen_zurueck": request.headers.get("HX-Current-URL", "") or reverse("kunden:postfach"),
    })  # fmt: skip


@require_POST
@rollen.recht_erforderlich("einlass.nutzen")
def gelesen(request, pk):
    stelle = _stelle(request)
    empfang = get_object_or_404(PostEmpfang.objects.filter(stelle=stelle), pk=pk)
    eulenpost.gelesen(empfang, request.user)
    if request.headers.get("HX-Request"):
        return render(request, "kunden/_eulenpost.html", {"eulenpost": eulenpost.stand(stelle)})
    zurueck = request.POST.get("zurueck", "")
    if not url_has_allowed_host_and_scheme(zurueck, allowed_hosts={request.get_host()}) or urlsplit(
        zurueck
    ).path == reverse("kunden:post_kopf"):  # nur ein Stück Kopfzeile
        zurueck = "kunden:postfach"
    return redirect(zurueck)
