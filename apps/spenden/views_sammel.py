"""Bescheinigungen für viele Spender verschicken – der geführte Ablauf (ADR 0284):
① Übersicht des Jahres in drei Gruppen, ② Vorschau je Weg, ③ Versand in Portionen, ④ Ergebnis.
Die Regeln stehen in ``apps/spenden/sammelversand.py``."""

from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.cache import never_cache

from apps.core import listen, mail
from apps.core.pdf import pdf_antwort
from apps.konten import rollen
from apps.konten.views import nicht_in_demo
from apps.serienbriefe.models import Vorlage
from apps.spenden import bestaetigung as bst
from apps.spenden import sammelversand as sv
from apps.spenden import versand
from apps.spenden.models import SpendenEinstellungen, Zuwendungsbestaetigung
from apps.spenden.views import _jahr, _jahre

SITZUNG = "spenden_sammelversand"
OHNE = "0"  # „ohne Dankesbrief“


def _lauf(request) -> dict | None:
    lauf = request.session.get(SITZUNG)
    return lauf if isinstance(lauf, dict) and lauf.get("weg") in sv.WEGE else None


def _merken(request, lauf: dict) -> None:
    request.session[SITZUNG] = lauf
    request.session.modified = True


@never_cache
@rollen.recht_erforderlich("spenden.bestaetigen")
def uebersicht(request):
    """① Wem noch eine Bestätigung zu schicken ist – per E-Mail, per Post oder noch gar nicht.
    POST: die angehakten Spender eines Wegs gehen in die Vorschau.
    Das gewählte Jahr gilt je Konto, bis ein anderes gewählt wird: Bescheinigungen für das
    Vorjahr verschickt man meist erst im neuen Jahr."""
    gemerkt = listen.filter_merken(request, "bescheinigungen_verschicken", ("jahr",))
    if gemerkt is not None:
        return gemerkt
    jahr = _jahr(request)
    gruppen = sv.gruppen(jahr)
    if request.method == "POST":
        weg = request.POST.get("weg", "")
        if weg not in sv.WEGE:
            raise Http404
        erlaubt = {z.pk for z in gruppen[weg]}
        gewaehlt = [int(p) for p in request.POST.getlist("spende") if p.isdigit()]
        gewaehlt = [p for p in dict.fromkeys(gewaehlt) if p in erlaubt]
        if not gewaehlt:
            messages.error(request, "Bitte mindestens einen Spender anhaken.")
            return redirect(f"{request.path}?jahr={jahr}#{weg}")
        from apps.serienbriefe import merken

        vorlage = merken.vorlage(request.user, f"sammel-{weg}", sv.standard_vorlage(weg))
        _merken(request, sv.neuer_lauf(jahr, weg, gewaehlt, vorlage))
        return redirect("spenden:verschicken_pruefen")
    return render(request, "spenden/verschicken.html", {
        "jahr": jahr, "jahre": _jahre(), "gruppen": gruppen, "schritt": 1,
        "email": gruppen[sv.EMAIL], "brief": gruppen[sv.BRIEF], "fehlt": gruppen[sv.FEHLT],
        "summe": {weg: sum(z.summe for z in liste) for weg, liste in gruppen.items()},
        "mail_eingerichtet": mail.eingerichtet(),
        "angaben_fehlen": SpendenEinstellungen.laden().fehlende_angaben(),
        "unterschrift": bst.eigene_unterschrift(request.user),
    })  # fmt: skip


@never_cache
@rollen.recht_erforderlich("spenden.bestaetigen")
def pruefen(request):
    """② Vorschau: Brief bzw. Mail und Bestätigung jedes gewählten Spenders zum Durchblättern,
    mit Wahl des Dankesbriefs. Hier wird nichts ausgestellt und nichts gesendet."""
    lauf = _lauf(request)
    if lauf is None or not lauf["offen"] or lauf["fertig"] or lauf["fehler"]:
        return redirect("spenden:verschicken")
    if request.method == "POST":  # anderer Dankesbrief
        wert = request.POST.get("vorlage", "")
        vorlage = (
            Vorlage.objects.filter(pk=wert).first() if wert.isdigit() and wert != OHNE else None
        )
        lauf["vorlage"] = vorlage.pk if vorlage else None
        if vorlage or wert == OHNE:  # beim nächsten Lauf auf diesem Weg wieder vorgewählt
            from apps.serienbriefe import merken

            merken.merken(request.user, f"sammel-{lauf['weg']}", vorlage)
        _merken(request, lauf)
        return redirect(f"{request.path}?zeige={request.POST.get('zeige', '0')}")
    zeige = request.GET.get("zeige", "0")
    zeige = min(max(int(zeige), 0), len(lauf["offen"]) - 1) if zeige.isdigit() else 0
    vorlage = Vorlage.objects.filter(pk=lauf["vorlage"]).first() if lauf["vorlage"] else None
    inhalt = sv.vorschau(lauf["offen"][zeige], lauf["weg"], vorlage, request.user)
    return render(request, "spenden/verschicken_pruefen.html", {
        "lauf": lauf, "weg": lauf["weg"], "jahr": lauf["jahr"], "schritt": 2,
        "inhalt": inhalt, "zeige": zeige, "nummer": zeige + 1, "anzahl": len(lauf["offen"]),
        "vor": zeige - 1 if zeige else None,
        "nach": zeige + 1 if zeige + 1 < len(lauf["offen"]) else None,
        "vorlagen": versand.vorlagen(), "standard": sv.standard_vorlage(lauf["weg"]),
        "vorlage_wert": str(vorlage.pk) if vorlage else OHNE,
        "unterschrift": bst.eigene_unterschrift(request.user),
    })  # fmt: skip


@nicht_in_demo
def _weiter(request, stand):
    if request.POST.get("aktion") == "abbrechen":
        stand["abgebrochen"] = True
        _merken(request, stand)
        return redirect("spenden:verschicken_ergebnis")
    stand = sv.portion(stand, request.user)
    _merken(request, stand)
    return redirect(
        "spenden:verschicken_lauf" if stand["offen"] else "spenden:verschicken_ergebnis"
    )


@never_cache
@rollen.recht_erforderlich("spenden.bestaetigen")
def lauf(request):
    """③ Der Versand selbst, in Portionen: Jeder POST arbeitet einige Sekunden; die Seite schickt
    das Formular von selbst wieder ab, bis nichts mehr offen ist."""
    stand = _lauf(request)
    if stand is None:
        return redirect("spenden:verschicken")
    if request.method == "POST":
        return _weiter(request, stand)
    if not stand["offen"]:
        return redirect("spenden:verschicken_ergebnis")
    erledigt = len(stand["fertig"]) + len(stand["fehler"])
    return render(request, "spenden/verschicken_lauf.html", {
        "lauf": stand, "weg": stand["weg"], "schritt": 3, "erledigt": erledigt,
        "gesamt": stand["gesamt"], "angehalten": stand.get("angehalten", ""),
        "begonnen": bool(erledigt) or bool(stand.get("angehalten")),
    })  # fmt: skip


@never_cache
@rollen.recht_erforderlich("spenden.bestaetigen")
def ergebnis(request):
    """④ Was geschehen ist – und bei Briefen die PDFs zum Drucken."""
    stand = _lauf(request)
    if stand is None:
        return redirect("spenden:verschicken")
    from apps.spenden.models import Spende

    namen = {
        s.pk: s.adresse.name
        for s in Spende.objects.filter(
            pk__in=[pk for pk, _ in stand["fehler"]] + stand["offen"]
        ).select_related("adresse")
    }
    return render(request, "spenden/verschicken_ergebnis.html", {
        "lauf": stand, "weg": stand["weg"], "jahr": stand["jahr"], "schritt": 4,
        "fertig": Zuwendungsbestaetigung.objects.filter(nummer__in=stand["fertig"])
                  .select_related("adresse").order_by("nummer"),
        "fehler": [(namen.get(pk, "–"), grund) for pk, grund in stand["fehler"]],
        "uebrig": [namen.get(pk, "–") for pk in stand["offen"]],
        "teile": sv.teile(stand) if stand["weg"] == sv.BRIEF else [],
        "je_pdf": sv.BRIEFE_JE_PDF,
    })  # fmt: skip


@rollen.recht_erforderlich("spenden.bestaetigen")
def briefe(request, teil):
    """Die Briefe des Laufs zum Drucken: je Spender Dankesbrief und Bestätigung."""
    stand = _lauf(request)
    inhalt = sv.briefe_pdf(stand, teil) if stand and stand["weg"] == sv.BRIEF else None
    if inhalt is None:
        raise Http404
    return pdf_antwort(inhalt, f"bescheinigungen-{stand['jahr']}-teil-{teil}.pdf")
