"""Beschreibung des Moduls Dienstplan für den Modulrahmen (ADR 0049). Ohne Datenbankzugriff."""

from apps.core.benachrichtigung import Art, Empfaengerwahl
from apps.core.module import Aushangseite, Modul


def menue(eintrag):
    return [
        ("Dienstpläne und Touren", [
            # steht vor dem Plan des Fahrdienstes
            ("dienstplan.sehen",
             eintrag("Plan Verteilung", "dienstplan:plan", genau=True) | {"rang": -1}),
        ]),
        ("Einstellungen/Dienstpläne", [
            ("dienstplan.planen", eintrag("Verteilung: Aufgaben und Besetzung",
                                          "dienstplan:einstellungen")),
        ]),
    ]  # fmt: skip


def meine_einsaetze(request):
    """Abschnitt „Verteilung“ auf „Meine Einsätze“: eigene Dienste der nächsten vier Wochen und
    eigene Ausfälle."""
    import datetime as dt

    from django.template.loader import render_to_string
    from django.utils import timezone

    from apps.dienstplan import plan
    from apps.dienstplan.models import Ausfall
    from apps.konten import rollen

    if not rollen.hat_recht(request.user, "dienstplan.sehen"):
        return ""
    heute = timezone.localdate()
    ich = plan.helfer_von(request.user)
    return render_to_string("dienstplan/_meine.html", {
        "ich": ich,
        "dienste": plan.einsaetze(ich, heute, heute + dt.timedelta(days=27)) if ich else [],
        "ausfaelle": Ausfall.objects.filter(helfer=ich, bis__gte=heute) if ich else [],
        "darf_melden": plan.darf_selbst_melden(request.user),
        "planen": rollen.hat_recht(request.user, "dienstplan.planen"),
    }, request=request)  # fmt: skip


def meine_termine(benutzer, von, bis):
    """Eigene Dienste in „Mein Kalender“ (ADR 0253): mit Uhrzeit, wenn die Aufgabe eine hat; ohne
    Erinnerung; Tage mit eigenem Ausfall fehlen."""
    import datetime as dt

    from django.urls import reverse
    from django.utils import timezone

    from apps.dienstplan import plan
    from apps.konten import rollen

    ich = plan.helfer_von(benutzer) if rollen.hat_recht(benutzer, "dienstplan.sehen") else None
    if ich is None:
        return None
    if von is None:
        return []
    ergebnis = []
    for p in plan.einsaetze(ich, von, bis - dt.timedelta(days=1)):
        if p.ausfall:
            continue
        a = p.aufgabe
        ganztags = a.von is None
        beginn = timezone.make_aware(dt.datetime.combine(p.datum, a.von or dt.time()))
        if ganztags:
            ende = beginn + dt.timedelta(days=1)
        elif a.bis and a.bis > a.von:
            ende = timezone.make_aware(dt.datetime.combine(p.datum, a.bis))
        else:
            ende = beginn + dt.timedelta(hours=1)
        ergebnis.append({
            "titel": f"Verteilung: {a.stelle}" + (f" ({a.name})" if a.name else ""),
            "beginn": beginn, "ende": ende, "ganztags": ganztags,
            "link": reverse("dienstplan:plan"),
            "uid": f"dienstplan-{a.pk}-{p.datum:%Y%m%d}@bintafeln",
        })  # fmt: skip
    return ergebnis


def fristen():
    from apps.dienstplan.plan import fristen_anwenden

    fristen_anwenden()


def auskunft_mitarbeiter(benutzer, pdf):
    from apps.adressen.models import Adresse
    from apps.core import ausfall as ausfallregeln
    from apps.dienstplan.models import Ausfall, Besetzung, Ersatz

    h = Adresse.objects.filter(konto=benutzer).first()
    if h is None or not (Besetzung.objects.filter(helfer=h).exists()
                         or Ausfall.objects.filter(helfer=h).exists()
                         or Ersatz.objects.filter(helfer=h).exists()):  # fmt: skip
        return
    pdf.ueberschrift("Dienstplan der Verteilung")
    pdf.absatz(f"Helfer: {h.name}{', Telefon ' + h.telefon if h.telefon else ''}"
               f"{', E-Mail ' + h.email if h.email else ''}.")  # fmt: skip
    feste = Besetzung.objects.filter(helfer=h).select_related("aufgabe__stelle__ausgabestelle")
    pdf.tabelle(["Feste Besetzung", "Ausgabestelle", "Wochentag"],
                [[str(b.aufgabe), str(b.aufgabe.stelle), b.aufgabe.wochentag] for b in feste],
                breiten=[0.4, 0.4, 0.2])  # fmt: skip
    pdf.tabelle(
        ["Ausfall von", "bis", "Grund", "Anmerkung"],
        [
            [
                f"{a.von:%d.%m.%Y}",
                f"{a.bis:%d.%m.%Y}",
                a.get_grund_display(),
                " · ".join(filter(None, [a.anmerkung, ausfallregeln.gesund_text(a)])),
            ]
            for a in Ausfall.objects.filter(helfer=h)
        ],
        breiten=[0.2, 0.2, 0.2, 0.4],
    )
    pdf.tabelle(["Eingesprungen am", "Aufgabe"],
                [[f"{e.datum:%d.%m.%Y}", str(e.aufgabe)]
                 for e in Ersatz.objects.filter(helfer=h).select_related("aufgabe")],
                breiten=[0.3, 0.7])  # fmt: skip


def aushang():
    from apps.dienstplan import aushang as seiten

    return [
        Aushangseite(
            "dienstplan",
            "Dienstplan einer Ausgabestelle",
            "dienstplan.planen",
            seiten.auswahl,
            seiten.folien,
            platz=seiten.platz,
            aendern=seiten.aendern,
            stempeln_standard=True,  # am Dienstplan-Monitor wird in der Vorgabe gestempelt
        )
    ]


def _ausfall_offen(schluessel: str) -> bool:
    """Benachrichtigung zu einem Ausfall: offen, solange ein Platz noch ohne Ersatz ist."""
    from apps.dienstplan.models import Ausfall
    from apps.dienstplan.plan import einsaetze

    a = Ausfall.objects.filter(pk=schluessel or 0).first()
    return bool(a) and any(p.fehlt for p in einsaetze(a.helfer, a.von, a.bis))


def _rechte_entzug(benutzer) -> set:
    """Das Tablet-Konto einer Ausgabestelle (ADR 0059) sieht den Dienstplan nur, wenn ein Admin
    ihn für diese Ausgabestelle ausdrücklich eingeschaltet hat."""
    stelle = getattr(benutzer, "stelle", None)
    if stelle is None or stelle.dienstplan_sichtbar:
        return set()
    return {"dienstplan.sehen", "dienstplan.planen"}


def _darf(*codes):
    def pruefen(benutzer):
        from apps.konten import rollen

        return any(rollen.hat_recht(benutzer, c) for c in codes)

    return pruefen


def _berechtigte():
    from apps.core.benachrichtigung import mit_recht

    return mit_recht("dienstplan.planen", "dienstplan.sehen")


_VORGABE = ("die Teamleitung der betroffenen Ausgabetage (im Dienstplan je Ausgabetag "
            "eingetragen), ohne Teamleitung alle, die den Dienstplan planen dürfen")  # fmt: skip


MODUL = Modul(
    kennung="dienstplan",
    benachrichtigungen=(
        Art("dienstplan_ausfall", "Dienstplan: Ausfall",
            "Entfällt, wenn bis zum Versand für alle betroffenen Plätze Ersatz eingetragen ist.",
            fuer=_darf("dienstplan.planen", "dienstplan.sehen"), offen=_ausfall_offen,
            wann="Sobald für eine Helferin oder einen Helfer ein Ausfall eingetragen wird.",
            wahl=Empfaengerwahl(_berechtigte, _VORGABE, fest=False)),
        Art("dienstplan_gesund", "Dienstplan: wieder gesund",
            fuer=_darf("dienstplan.planen", "dienstplan.sehen"),
            wann="Sobald sich jemand vor dem Ende des Ausfalls wieder gesund meldet.",
            wahl=Empfaengerwahl(_berechtigte, _VORGABE, fest=False)),
    ),
    titel="Dienstplan der Verteilung",
    beschreibung="Dienstplan je Ausgabestelle und Ausgabetag: Aufgaben, feste Besetzung, Ausfälle "
    "und Ersatz, Teamleitung wird benachrichtigt, PDF zum Aushängen",
    app_label="dienstplan",
    pfade=("/dienstplan/",),
    rechte=(
        ("dienstplan.sehen", "Dienstplan und eigene Dienste sehen",
         "Ausfall selbst melden, wenn in den Einstellungen des Dienstplans erlaubt."),
        ("dienstplan.planen", "Dienstplan planen: Ersatz, Ausfälle, Aufgaben, Besetzung",
         "Bekommt Ausfälle per E-Mail, wenn für den Tag keine Teamleitung eingetragen ist."),
    ),
    vorgaben={"Büro": ("dienstplan.sehen", "dienstplan.planen"),
              "Verteilung": ("dienstplan.sehen",), "Ausgabestelle": ("dienstplan.sehen",)},
    kapitel=(("dienstplan", "Dienstplan der Verteilung",
              ("dienstplan.sehen", "dienstplan.planen")),),
    menue=menue,
    meine_einsaetze=meine_einsaetze,
    meine_termine=meine_termine,
    einsaetze_recht="dienstplan.sehen",
    fristen=fristen,
    auskunft_mitarbeiter=auskunft_mitarbeiter,
    sicherung_bereich="mitarbeitende",
    aushang=aushang,
    rechte_entzug=_rechte_entzug,
)  # fmt: skip
