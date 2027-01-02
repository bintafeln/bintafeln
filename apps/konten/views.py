import logging
from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.views import PasswordResetConfirmView
from django.core.cache import cache
from django.db.models import Q
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.cache import add_never_cache_headers
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.safestring import mark_safe
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_POST
from django_otp import login as otp_login
from django_otp import match_token

from apps.core import anlaesse, druckansicht, mail, module, push
from apps.konten import anmeldeprotokoll, einladung, passwort_regeln, rollen, zwei_faktor
from apps.konten.forms import AnmeldeEinstellungenForm, AnmeldeForm, CodeForm, ZweiterSchrittForm
from apps.konten.models import AnmeldeEinstellungen, Benutzer, VertrautesGeraet

logger = logging.getLogger(__name__)


def _ziel(request) -> str:
    ziel = request.POST.get("next") or request.GET.get("next") or ""
    if url_has_allowed_host_and_scheme(
        ziel, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return ziel
    return "core:start"


SITZUNG_ZWEITER_SCHRITT = "anmeldung_zweiter_schritt"
ZWEITER_SCHRITT_MINUTEN = 5
ZWEITER_SCHRITT_VERSUCHE = 5


@never_cache
@sensitive_post_parameters("password")
def anmelden(request):
    """Schritt 1: Benutzername und Passwort. Mit Zwei-Faktor-Gerät weiter zu Schritt 2.

    ``never_cache``, damit der Browser kein altes Anmeldeformular mit veraltetem CSRF-Token
    aus dem Cache (auch Zurück-Taste) wiederverwendet (ADR 0119)."""
    if request.user.is_authenticated:
        return redirect("core:start")
    form = AnmeldeForm(request, data=request.POST or None)
    if request.method == "POST" and form.is_valid():
        if form.braucht_code:
            request.session.cycle_key()
            request.session[SITZUNG_ZWEITER_SCHRITT] = {
                "b": form.benutzer.pk, "backend": form.benutzer.backend,
                "zeit": timezone.now().timestamp(), "next": _ziel(request), "versuche": 0,
            }  # fmt: skip
            return redirect("konten:anmelden_code")
        login(request, form.benutzer)
        if form.geraet is not None:
            otp_login(request, form.geraet)
        anmeldeprotokoll.eintragen(request, form.benutzer.get_username(), True,
                                   benutzer=form.benutzer)  # fmt: skip
        return redirect(_ziel(request))
    return render(
        request,
        "konten/anmelden.html",
        {
            "form": form,
            "next": request.GET.get("next", ""),
            "mail": mail.eingerichtet(),
            **_demo_zugaenge(),
            **anlaesse.fuer_anmeldung(request),
        },
    )


@never_cache
@sensitive_post_parameters("otp_token")
def anmelden_code(request):
    """Schritt 2: Zwei-Faktor-Code. Gilt nur kurz nach Schritt 1 und für wenige Versuche.

    ``never_cache`` wie bei Schritt 1 gegen ein veraltetes Formular aus dem Browser-Cache."""
    if request.user.is_authenticated:
        return redirect("core:start")
    offen = request.session.get(SITZUNG_ZWEITER_SCHRITT)
    benutzer = None
    if offen and timezone.now().timestamp() - offen["zeit"] < ZWEITER_SCHRITT_MINUTEN * 60:
        benutzer = get_user_model().objects.filter(pk=offen["b"], is_active=True).first()
    if benutzer is None:
        request.session.pop(SITZUNG_ZWEITER_SCHRITT, None)
        messages.error(request, "Bitte zuerst Benutzername und Passwort eingeben.")
        return redirect("konten:anmelden")
    form = ZweiterSchrittForm(benutzer, data=request.POST or None)
    if request.method == "POST":
        if form.is_valid():
            request.session.pop(SITZUNG_ZWEITER_SCHRITT, None)
            login(request, benutzer, backend=offen["backend"])
            otp_login(request, form.geraet)
            anmeldeprotokoll.eintragen(request, benutzer.get_username(), True, benutzer=benutzer)
            antwort = redirect(offen["next"])
            if form.cleaned_data.get("vertrauen"):
                zwei_faktor.geraet_vertrauen(request, antwort, benutzer)
            return antwort
        anmeldeprotokoll.eintragen(request, benutzer.get_username(), False,
                                   benutzer=benutzer, grund="Zwei-Faktor")  # fmt: skip
        offen["versuche"] += 1
        if offen["versuche"] >= ZWEITER_SCHRITT_VERSUCHE:
            request.session.pop(SITZUNG_ZWEITER_SCHRITT, None)
            messages.error(request, "Zu viele falsche Codes. Bitte neu anmelden.")
            return redirect("konten:anmelden")
        request.session[SITZUNG_ZWEITER_SCHRITT] = offen
    return render(request, "konten/anmelden_code.html", {"form": form, "benutzer": benutzer})


def _demo_zugaenge() -> dict:
    if not settings.DEMO:
        return {}
    from apps.core.demo import KONTEN, tablet_zugang

    konten = [(name, " und ".join(namen)) for name, _, _, namen, _ in KONTEN]
    tablet = tablet_zugang()
    return {
        "demo_konten": konten + ([tablet] if tablet else []),
        "demo_passwort": settings.DEMO_PASSWORT,
    }


def nicht_in_demo(ansicht):
    """In der öffentlichen Demo gesperrt, damit niemand andere Besucher aussperrt."""

    @wraps(ansicht)
    def pruefen(request, *args, **kwargs):
        if settings.DEMO:
            messages.error(request, "In der Demoversion nicht möglich.")
            return redirect("konten:mein_konto")
        return ansicht(request, *args, **kwargs)

    return pruefen


VERGESSEN_SPERRE = 5 * 60  # höchstens eine Mail je Konto in fünf Minuten


@sensitive_post_parameters("eingabe")
def passwort_vergessen(request):
    """Schickt einen Link zum Zurücksetzen. Verrät nie, ob es das Konto gibt."""
    if not mail.eingerichtet():
        raise Http404
    if request.method == "POST":
        eingabe = request.POST.get("eingabe", "").strip()
        if eingabe:
            treffer = (
                get_user_model()
                .objects.filter(
                    Q(username__iexact=eingabe) | Q(email__iexact=eingabe), is_active=True
                )
                .exclude(email="")
            )
            for benutzer in treffer:
                if cache.add(f"passwort-vergessen:{benutzer.pk}", True, VERGESSEN_SPERRE):
                    try:
                        einladung.senden(request, benutzer, einladung.ZURUECKSETZEN)
                    except mail.MailFehler:
                        logger.warning(
                            "Mail zum Zurücksetzen nicht gesendet (Konto %s)", benutzer.pk
                        )
        messages.info(
            request,
            "Falls es dazu ein Konto mit hinterlegter E-Mail-Adresse gibt, ist eine Mail mit "
            "einem Link unterwegs. Bitte auch im Spam-Ordner nachsehen.",
        )
        return redirect("konten:anmelden")
    return render(request, "konten/passwort_vergessen.html")


class PasswortSetzen(PasswordResetConfirmView):
    """Neues Passwort über den Link aus Einladung oder Zurücksetzen-Mail."""

    template_name = "konten/passwort_setzen.html"
    success_url = reverse_lazy("konten:anmelden")

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        passwort_regeln.anbringen(form, "new_password1", "new_password2", benutzer=form.user)
        return form

    def form_valid(self, form):
        antwort = super().form_valid(form)
        form.user.passwort_aendern = False
        form.user.save(update_fields=["passwort_aendern"])
        messages.success(self.request, "Ihr Passwort ist gespeichert. Bitte jetzt anmelden.")
        return antwort


@require_POST
def abmelden(request):
    logout(request)
    return redirect("konten:anmelden")


@never_cache
@login_required
@nicht_in_demo
@sensitive_post_parameters("old_password", "new_password1", "new_password2")
def passwort_aendern(request):
    """Eigenes Passwort ändern; Pflicht nach einem Startpasswort."""
    if request.user.stelle_id:  # Konto einer Ausgabestelle: Passwort setzt der Admin (ADR 0059)
        raise Http404
    form = PasswordChangeForm(request.user, request.POST or None)
    passwort_regeln.anbringen(form, "new_password1", "new_password2", benutzer=request.user)
    if request.method == "POST" and form.is_valid():
        benutzer = form.save(commit=False)
        benutzer.passwort_aendern = False
        benutzer.save()
        update_session_auth_hash(request, benutzer)  # angemeldet bleiben
        messages.success(request, "Ihr Passwort wurde geändert.")
        return redirect("core:start")
    return render(
        request,
        "konten/passwort_aendern.html",
        {"form": form, "pflicht": request.user.passwort_aendern},
    )


@login_required
def mein_konto(request):
    return render(
        request,
        "konten/mein_konto.html",
        {
            "zwei_faktor_aktiv": zwei_faktor.app_geraet(request.user) is not None,
            "zwei_faktor_pflicht": zwei_faktor.ist_pflicht(request.user),
            "notfallcodes_uebrig": zwei_faktor.notfallcodes_uebrig(request.user),
            "form": CodeForm(),
            "geraete": _vertraute_geraete(request.user),
            "vertrauen_tage": zwei_faktor.vertrauen_tage(),
            "zwei_faktor_erlaubt": zwei_faktor.erlaubt(request.user),
            "modul_konto": module.mein_konto(request),
            "unterschrift": _eigene_unterschrift(request.user),
            "druckansicht": druckansicht.aktiv(request),
            "darstellungen": Benutzer.Darstellung.choices,
            "push_schluessel": push.oeffentlicher_schluessel(),
        },
    )


@login_required
@require_POST
def darstellung(request):
    """Helle oder dunkle Oberfläche für das eigene Konto (ADR 0164)."""
    wahl = request.POST.get("darstellung", "")
    if wahl in Benutzer.Darstellung.values:
        request.user.darstellung = wahl
        request.user.save(update_fields=["darstellung"])
    return redirect(reverse("konten:mein_konto") + "#darstellung")


@login_required
@require_POST
def geburtstagsbrief_gesehen(request):
    """„Gratuliert“ bzw. „Danke!“ im Geburtstagsbrief der Startseite (ADR 0170): merkt nur für
    das eigene Konto und nur, was ihm gerade als Brief zusteht."""
    import datetime as dt

    from apps.konten import geburtstage

    eintraege = []
    for wert in request.POST.getlist("gruss"):
        nummer, _, tag = wert.partition(":")
        try:
            eintraege.append((int(nummer), dt.date.fromisoformat(tag)))
        except ValueError:
            continue
    geburtstage.gesehen(request.user, eintraege, timezone.localdate())
    return redirect("core:start")


def _eigene_unterschrift(benutzer):
    """Die eigene Unterschrift für Zuwendungsbestätigungen (ADR 0130) – nur für Konten, die
    Bestätigungen ausstellen dürfen; „Mein Konto“ ist der Ort, sie zu ändern oder zu löschen."""
    if benutzer.stelle_id or not rollen.hat_recht(benutzer, "spenden.bestaetigen"):
        return None
    from apps.spenden.models import Unterschrift

    return Unterschrift.objects.filter(benutzer=benutzer).first() or False


def _vertraute_geraete(benutzer):
    zwei_faktor.geraete_aufraeumen()
    return benutzer.vertraute_geraete.all()


@login_required
@require_POST
def geraet_entfernen(request, pk=None):
    """Ein vertrautes Gerät (oder alle) des eigenen Kontos entfernen."""
    geraete = request.user.vertraute_geraete.all()
    if pk is not None:
        geraete = geraete.filter(pk=pk)
    anzahl = geraete.delete()[0]
    if anzahl:
        messages.success(request, "Entfernt. Dort ist bei der nächsten Anmeldung wieder ein Code "
                         "nötig." if pk else "Alle vertrauten Geräte entfernt.")  # fmt: skip
    return redirect("konten:mein_konto")


def _codes_anzeigen(request, codes):
    antwort = render(request, "konten/notfallcodes.html", {"codes": codes})
    add_never_cache_headers(antwort)
    return antwort


@never_cache
@login_required
@nicht_in_demo
@sensitive_post_parameters("code")
def zwei_faktor_einrichten(request):
    if not zwei_faktor.erlaubt(request.user):
        raise Http404
    # Schon eingerichtet: nur weiter, wenn „Neu einrichten“ gerade mit einem Code freigegeben wurde
    neu = zwei_faktor.app_geraet(request.user) is not None
    if neu and not zwei_faktor.neu_freigegeben(request):
        return redirect("konten:mein_konto")
    geraet = zwei_faktor.neues_app_geraet(request.user)
    form = CodeForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if zwei_faktor.einrichtung_bestaetigen(geraet, form.cleaned_data["code"]):
            zwei_faktor.neu_erledigt(request)
            otp_login(request, geraet)
            messages.success(
                request,
                "Zwei-Faktor-Anmeldung ist neu eingerichtet. Die bisherige App und die alten "
                "Notfallcodes gelten nicht mehr."
                if neu
                else "Zwei-Faktor-Anmeldung ist eingerichtet.",
            )
            return _codes_anzeigen(request, zwei_faktor.notfallcodes_erzeugen(request.user))
        form.add_error("code", "Der Code stimmt nicht. Bitte den aktuellen Code der App eingeben.")
    return render(
        request,
        "konten/zwei_faktor_einrichten.html",
        {
            "form": form,
            "qr_code": mark_safe(zwei_faktor.qr_code_svg(geraet)),  # noqa: S308 – selbst erzeugt
            "schluessel": zwei_faktor.schluessel_als_text(geraet),
            "einrichtungs_link": geraet.config_url,
            "pflicht": zwei_faktor.ist_pflicht(request.user),
            "neu": neu,
        },
    )


@require_POST
@login_required
@nicht_in_demo
@sensitive_post_parameters("code")
def zwei_faktor_neu(request):
    """„Mein Konto“: Zwei-Faktor neu einrichten (neues Handy, andere App). Erst mit einem
    gültigen Code – aus der bisherigen App oder ein Notfallcode – geht es zur Einrichtung; das
    bisherige Gerät gilt, bis das neue bestätigt ist."""
    if zwei_faktor.app_geraet(request.user) is None:
        return redirect("konten:zwei_faktor_einrichten")
    form = CodeForm(request.POST)
    if form.is_valid() and match_token(
        request.user, zwei_faktor.code_bereinigen(form.cleaned_data["code"])
    ):
        zwei_faktor.neu_freigeben(request)
        return redirect("konten:zwei_faktor_einrichten")
    messages.error(request, "Der Code stimmt nicht. Es bleibt alles, wie es ist.")
    return redirect("konten:mein_konto")


@require_POST
@login_required
@sensitive_post_parameters("code")
def notfallcodes_neu(request):
    """Neue Notfallcodes nur mit einem gültigen Code – sonst könnte, wer an einen angemeldeten,
    unbeaufsichtigten Rechner kommt, sich den zweiten Faktor dauerhaft verschaffen."""
    if zwei_faktor.app_geraet(request.user) is None:
        return redirect("konten:mein_konto")
    form = CodeForm(request.POST)
    if not (form.is_valid() and match_token(
        request.user, zwei_faktor.code_bereinigen(form.cleaned_data["code"])
    )):  # fmt: skip
        messages.error(request, "Der Code stimmt nicht. Die bisherigen Notfallcodes gelten weiter.")
        return redirect("konten:mein_konto")
    return _codes_anzeigen(request, zwei_faktor.notfallcodes_erzeugen(request.user))


@require_POST
@login_required
@sensitive_post_parameters("code")
def zwei_faktor_abschalten(request):
    if zwei_faktor.ist_pflicht(request.user):
        messages.error(request, "Für Ihre Rolle ist die Zwei-Faktor-Anmeldung Pflicht.")
        return redirect("konten:mein_konto")
    form = CodeForm(request.POST)
    if form.is_valid() and match_token(
        request.user, zwei_faktor.code_bereinigen(form.cleaned_data["code"])
    ):
        zwei_faktor.abschalten(request.user)
        messages.success(request, "Zwei-Faktor-Anmeldung wurde abgeschaltet.")
    else:
        messages.error(request, "Der Code stimmt nicht. Zwei-Faktor bleibt eingeschaltet.")
    return redirect("konten:mein_konto")


@never_cache
@rollen.recht_erforderlich("einstellungen.rollen")
def anmelde_einstellungen(request):
    form = AnmeldeEinstellungenForm(request.POST or None, instance=AnmeldeEinstellungen.laden())
    if request.method == "POST" and form.is_valid():
        form.save()
        if not form.instance.vertrauen_tage:
            VertrautesGeraet.objects.all().delete()  # ausgeschaltet: niemand bleibt vertraut
        if not form.instance.stellen_zwei_faktor and zwei_faktor.stellen_abschalten():
            messages.info(request, "Zwei-Faktor bei den Konten der Ausgabestellen entfernt.")
        messages.success(request, "Einstellungen gespeichert.")
        return redirect("konten:anmelde_einstellungen")
    anzahl = VertrautesGeraet.objects.filter(gueltig_bis__gt=timezone.now()).count()
    return render(request, "konten/anmelde_einstellungen.html", {"form": form, "anzahl": anzahl})


@rollen.recht_erforderlich("protokoll.sehen")
def anmeldeprotokoll_ansicht(request):
    """Anmeldungen, Fehlversuche und Abmeldungen mit IP-Adresse und Browser/System (ADR 0117)."""
    from django.core.paginator import Paginator
    from django.db.models import Q

    from apps.core import listen
    from apps.konten.models import AnmeldeProtokoll

    eintraege = AnmeldeProtokoll.objects.select_related("benutzer")
    nur = request.GET.get("nur", "")
    if nur == "fehlversuche":
        eintraege = eintraege.filter(erfolg=False)
    elif nur == "abmeldungen":
        eintraege = eintraege.filter(grund__startswith=anmeldeprotokoll.ABMELDUNG)
    suche = (request.GET.get("q") or "").strip()
    if suche:
        # Konten der Ausgabestellen heißen intern „ausgabestelle-8“: auch nach dem Namen suchen
        stellen = get_user_model().objects.filter(stelle__name__icontains=suche)
        eintraege = eintraege.filter(
            Q(benutzername__icontains=suche) | Q(ip__icontains=suche)
            | Q(benutzername__in=stellen.values("username"))
        )  # fmt: skip
    eintraege, sort = listen.sortieren(eintraege, request.GET.get("sort", ""), {
        "zeitpunkt": ("zeitpunkt",),
        "benutzername": ("benutzername", "zeitpunkt"),
        "ergebnis": ("erfolg", "grund", "zeitpunkt"),
        "ip": ("ip", "zeitpunkt"),
        "browser": ("browser", "zeitpunkt"),
    }, "-zeitpunkt")  # fmt: skip
    seite = Paginator(eintraege, 50).get_page(request.GET.get("seite"))
    # Statt des internen Kontonamens den Namen der Ausgabestelle zeigen (auch bei Fehlversuchen,
    # die an kein Konto gebunden sind)
    namen = dict(get_user_model().objects.filter(
        stelle__isnull=False, username__in={e.benutzername for e in seite}
    ).values_list("username", "stelle__name"))  # fmt: skip
    for e in seite:
        e.stelle_name = namen.get(e.benutzername, "")
    return render(request, "konten/anmeldeprotokoll.html", {
        "seite": seite, "nur": nur, "q": suche, "sort": sort,
        "tage": AnmeldeEinstellungen.laden().protokoll_tage,
    })  # fmt: skip


@login_required
def benachrichtigungen(request):
    """Wie oft die eigenen Benachrichtigungen kommen (ADR 0086); jede Person wählt selbst."""
    if request.user.stelle_id:  # Konto einer Ausgabestelle bekommt keine Benachrichtigungen
        raise Http404
    import contextlib
    import datetime as dt

    from apps.core import benachrichtigung as b
    from apps.core.models import BenachrichtigungsWahl, BenachrichtigungsZeit

    arten = b.arten_fuer(request.user)
    zeit = BenachrichtigungsZeit.fuer(request.user)
    if request.method == "POST":
        for art in arten:
            wert = request.POST.get(f"art_{art.kennung}", b.SOFORT)
            if wert not in dict(b.wahlmoeglichkeiten(art)):
                wert = b.SOFORT
            if wert == b.SOFORT:
                BenachrichtigungsWahl.objects.filter(benutzer=request.user,
                                                     art=art.kennung).delete()  # fmt: skip
            else:
                BenachrichtigungsWahl.objects.update_or_create(
                    benutzer=request.user, art=art.kennung, defaults={"haeufigkeit": wert}
                )
        with contextlib.suppress(ValueError):
            zeit.uhrzeit = dt.time.fromisoformat(request.POST.get("uhrzeit", "07:00"))
        tag = request.POST.get("wochentag", "0")
        zeit.wochentag = int(tag) if tag.isdigit() and int(tag) < 7 else 0
        zeit.save()
        messages.success(request, "Benachrichtigungen gespeichert.")
        return redirect("konten:benachrichtigungen")
    zeilen = [{"art": a, "wahl": b.haeufigkeit(request.user, a.kennung),
               "moeglich": b.wahlmoeglichkeiten(a)} for a in arten]  # fmt: skip
    return render(request, "konten/benachrichtigungen.html", {
        "zeilen": zeilen, "zeit": zeit, "wochentage": BenachrichtigungsZeit._meta.get_field(
            "wochentag").choices, "ohne_mail": not request.user.email,
    })  # fmt: skip
