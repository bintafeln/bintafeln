"""Beschreibung des Moduls Warteliste für den Modulrahmen (ADR 0049). Ohne Datenbankzugriff."""

from apps.core.mailuebersicht import Mail
from apps.core.module import Modul


def menue(eintrag):
    from apps.warteliste import vorberechnung

    # Zahl der offenen Fälle als Abzeichen – nur aus dem Cache (ohne teure Neuberechnung); so sieht
    # man schon im Menü, wie viel bei „Abgleich“ bzw. „Doppelte Anträge“ zur Bearbeitung ansteht.
    abgleich = eintrag("Abgleich mit Kundenstamm", "warteliste:abgleich")
    if offen := vorberechnung.anzahl_abgleich():
        abgleich["zahl"] = offen
        abgleich["zahl_titel"] = "Anträge mit möglichem Treffer im Kundenstamm"
    doppelte = eintrag("Doppelte Anträge", "warteliste:dubletten")
    if offen := vorberechnung.anzahl_dubletten():
        doppelte["zahl"] = offen
        doppelte["zahl_titel"] = "mögliche Dubletten-Paare"
    # Liegt noch kein Ergebnis im Cache (z. B. nach einer Entscheidung, die ihn verwirft), schon
    # beim Blick aufs Menü im Hintergrund vorrechnen – dann ist die Seite beim Öffnen meist da,
    # auch wenn man direkt über das Abzeichen hinspringt (ergänzt den periodischen Warmlauf).
    if vorberechnung.kalt():
        vorberechnung.vorwaermen()
    return [
        ("Anträge und Warteliste", [
            ("warteliste.sehen", eintrag("Warteliste", "warteliste:liste", genau=True)),
            ("warteliste.sehen", eintrag("Termine", "warteliste:termine")),
            ("warteliste.bearbeiten", abgleich),
            ("warteliste.bearbeiten", doppelte),
            ("warteliste.sehen", eintrag("Streichungsliste", "warteliste:streichungsliste")),
        ]),
        ("Einstellungen/Anträge und Warteliste", [
            ("einstellungen.warteliste",
             eintrag("Warteliste und Einladungen", "warteliste:einstellungen")),
        ]),
    ]  # fmt: skip


def fristen():
    from apps.warteliste import ablauf

    ablauf.automatik()


def auskunft_antrag(antrag, pdf):
    from apps.warteliste import ablauf

    ablauf.auskunft(antrag, pdf)


def nach_aufnahme(request, a):
    """Nach der Aufnahme zurück zur Terminliste: zum Termin, zu dem der Antrag eingeladen war,
    sonst zum heutigen Termin. Nur für wer die Warteliste sehen darf."""
    from django.urls import reverse
    from django.utils import timezone

    from apps.konten import rollen
    from apps.warteliste.models import Termin, Wartestand

    if not rollen.hat_recht(request.user, "warteliste.sehen"):
        return None
    ws = Wartestand.objects.filter(antrag=a).select_related("termin").first()
    termin = (ws and ws.termin) or Termin.objects.filter(datum=timezone.localdate()).first()
    if not termin:
        return None
    return reverse("warteliste:termin", args=[termin.pk]), f"Zurück zur Terminliste ({termin})"


def antrag_status(request, a):
    """Mit der Warteliste gibt es auf der Antragsseite nur ihren Status (der Antragsstatus folgt
    daraus: aufgenommen → erledigt, gestrichen → abgelehnt). Ohne Wartestand bleibt der
    Antragsstatus."""
    from django.template.loader import render_to_string

    from apps.konten import rollen
    from apps.warteliste.forms import STATUS_HAND
    from apps.warteliste.models import Wartestand

    if not rollen.hat_recht(request.user, "warteliste.sehen"):
        return ""
    ws = Wartestand.objects.filter(antrag=a).first()
    if ws is None:
        return ""
    hand = [wert for wert, _ in STATUS_HAND]
    # Den aktuellen Status immer zeigen, auch wenn er von selbst entsteht (neu, eingeladen …)
    auswahl = list(STATUS_HAND)
    if ws.status not in hand:
        auswahl.insert(0, (ws.status, ws.get_status_display()))
    return render_to_string("warteliste/_antrag_status.html", {
        "a": a, "ws": ws, "auswahl": auswahl, "hand": hand,
        "darf": rollen.hat_recht(request.user, "warteliste.bearbeiten"),
    }, request=request)  # fmt: skip


def antrag_abschnitt(request, a):
    """Warteliste-Abschnitt auf der ganzen Antragsseite (ADR 0115): Termin, Einladen und die
    Einladungs-/Absage-Historie sowie – nachgeladen – ähnliche Haushalte. Nur wenn der Antrag auf
    der Warteliste steht und man sie sehen darf."""
    from django.template.loader import render_to_string

    from apps.konten import rollen
    from apps.warteliste import ablauf
    from apps.warteliste.forms import EinladenForm
    from apps.warteliste.models import Wartestand

    if not rollen.hat_recht(request.user, "warteliste.sehen"):
        return ""
    ws = Wartestand.objects.filter(antrag=a).select_related("termin").first()
    if ws is None:
        return ""
    return render_to_string("warteliste/_antrag_panel.html", {
        "a": a, "ws": ws, "darf": rollen.hat_recht(request.user, "warteliste.bearbeiten"),
        "einladen": EinladenForm(termine=ablauf.kommende_termine()),
        "einladungen": a.einladungen.all(),
    }, request=request)  # fmt: skip


def suchen(benutzer, begriff, grenze):
    from django.db.models import Q
    from django.urls import reverse

    from apps.konten import rollen
    from apps.warteliste.models import Termin

    if not rollen.hat_recht(benutzer, "warteliste.sehen"):
        return []
    termine = Termin.objects.filter(Q(ort__icontains=begriff) | Q(anmerkung__icontains=begriff))
    return [(f"Termin {t}", reverse("warteliste:termin", args=[t.pk]), "Warteliste")
            for t in termine[: grenze + 1]]  # fmt: skip


def kalender(benutzer, von, bis):
    """Termine der Warteliste im Kalender (ADR 0250): Tag, Uhrzeit, Ort – keine Namen."""
    from apps.konten import rollen

    if not rollen.hat_recht(benutzer, "warteliste.sehen"):
        return None
    if von is None:
        return []
    return kalender_alle(von, bis)


def kalender_alle(von, bis):
    """Dieselben Termine ohne Blick auf eine Person – so schreibt sie der Kalender auch zum
    Anbieter (ADR 0291). Nur Tag, Uhrzeit, Ort und die Anmerkung des Termins, nie Namen."""
    import datetime as dt

    from django.urls import reverse
    from django.utils import timezone

    from apps.warteliste import ablauf
    from apps.warteliste.models import Termin

    ergebnis = []
    for t in Termin.objects.filter(datum__gte=von, datum__lt=bis):
        beginn = timezone.make_aware(dt.datetime.combine(t.datum, t.von))
        ende = (timezone.make_aware(dt.datetime.combine(t.datum, t.bis)) if t.bis
                else beginn + dt.timedelta(hours=1))  # fmt: skip
        ergebnis.append({
            "titel": "Neuanmeldung" + (f" – {t.anmerkung}" if t.anmerkung else ""),
            "beginn": beginn, "ende": ende, "ganztags": False, "ort": ablauf.ort(t),
            "link": reverse("warteliste:termin", args=[t.pk]),
            "uid": f"warteliste-{t.pk}@bintafeln",
        })  # fmt: skip
    return ergebnis


def uebersetzungen():
    from django.urls import reverse

    from apps.core.uebersetzungen import Bereich
    from apps.warteliste import ablauf

    return [Bereich(
        "Warteliste: Einladungen und Absagen",
        "Mails an Antragstellende zu einem Anmeldetermin. Fehlt die Übersetzung eines "
        "geänderten Textes, geht die Mail in dieser Sprache nur auf Deutsch hinaus.",
        "einstellungen.warteliste", reverse("warteliste:texte"),
        "Einladungstexte in anderen Sprachen",
        fehlt=tuple(s.deutsch for s in ablauf.sprachen_mit_luecke()),
        eigene=bool(ablauf.eigene_deutsche_texte()),
    )]  # fmt: skip


MODUL = Modul(
    kennung="warteliste",
    uebersetzungen=uebersetzungen,
    mails=(
        Mail("Warteliste: Einladung, Absage, Erinnerung",
             "Wenn jemand in der Warteliste einlädt, absagt oder streicht – mit dem Text der "
             "jeweiligen Sprache.",
             "Die antragstellende Person.",
             ("Warteliste und Einladungen", "warteliste:einstellungen",
              "einstellungen.warteliste")),
    ),
    titel="Warteliste",
    beschreibung="Anträge zu Terminen einladen: Wartestatus, Einladungen, Absagen, Streichungen",
    app_label="warteliste",
    pfade=("/warteliste/",),
    rechte=(
        ("warteliste.sehen", "Warteliste, Termine, Druckliste und Streichungsliste ansehen", ""),
        ("warteliste.bearbeiten", "Einladen, absagen, Status setzen, Termine anlegen, "
         "Dubletten und Abgleich mit dem Kundenstamm", "Verschickt Mails an Antragsteller."),
        ("einstellungen.warteliste", "Warteliste einstellen: Mailtexte, Fristen, Sperrzeit", ""),
    ),
    vorgaben={"Büro": ("warteliste.sehen", "warteliste.bearbeiten")},
    kapitel=(
        ("warteliste", "Warteliste: einladen, Termine, Streichungen",
         ("warteliste.sehen", "einstellungen.warteliste")),
    ),
    menue=menue,
    kalender=kalender,
    kalender_alle=kalender_alle,
    fristen=fristen,
    auskunft_antrag=auskunft_antrag,
    antrag=antrag_abschnitt,
    antrag_status=antrag_status,
    nach_aufnahme=nach_aufnahme,
    suchen=suchen,
    sicherung_bereich="antraege",
)  # fmt: skip
