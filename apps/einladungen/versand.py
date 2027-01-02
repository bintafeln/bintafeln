"""Einladungen senden (ADR 0298): Mail mit den Knöpfen „Ich komme“ und „Ich komme nicht“, Versand
in Portionen, Erinnerung an alle ohne Antwort. Jede Mail geht einzeln hinaus, mit eigenem Link."""

from django.db import transaction
from django.utils import timezone
from django.utils.html import escape

from apps.core import mail, spiegel
from apps.einladungen import gaeste
from apps.einladungen.models import Einladung, Gast

FEHLER_HINTEREINANDER = 3
ERINNERUNG = "Wir haben noch keine Antwort von Ihnen und möchten Sie an unsere Einladung erinnern."
ERINNERUNG_DU = "Wir haben noch keine Antwort von dir und erinnern dich an unsere Einladung."
# Platzhalter im Text: (Name im Text, Name auf dem Kärtchen, Erklärung)
PLATZHALTER = [
    ("anrede", "Briefanrede", "„Sehr geehrte Frau Muster,“ – bei „Du“ „Liebe Erika,“"),
    ("anrede_du", "Liebe/Lieber + Vorname", "immer die persönliche Anrede: „Liebe Erika,“"),
    ("name", "Ganzer Name", "ganzer Name bzw. Organisation"),
    ("anlass", "Anlass", "der Anlass von oben"),
    ("datum", "Tag", "der Tag der Veranstaltung"),
    ("uhrzeit", "Uhrzeit", "Beginn und Ende"),
    ("ort", "Ort", "der Ort von oben"),
    ("antwort_bis", "Antwort bis", "der letzte Tag für die Antwort"),
    ("tafel", "Name der Tafel", "der Name aus den Tafel-Einstellungen"),
]
M = Gast.Mail


class VersandFehler(Exception):
    pass


def beispiel(e: Einladung) -> Gast:
    """Erfundener Gast für die Vorschau."""
    return Gast(
        einladung=e,
        name="Erika Beispiel",
        werte={"anrede": "Sehr geehrte Frau Beispiel,", "anrede_du": "Liebe Erika,"},
    )


def link(basis: str, g: Gast) -> str:
    from django.urls import reverse

    if g.pk is None:  # Vorschau und Testmail: kein echter Link
        return basis.rstrip("/") + "/einladungen/antwort/…/"
    return basis.rstrip("/") + reverse("einladungen:antwort", args=[gaeste.marke(g)])


def _werte(e: Einladung, g: Gast) -> dict:
    from apps.core.models import TafelEinstellungen

    anrede = g.werte.get("anrede") or f"Guten Tag {g.name},"
    anrede_du = g.werte.get("anrede_du") or f"Hallo {g.name},"
    return {
        "anrede": anrede_du if e.du else anrede, "anrede_du": anrede_du, "name": g.name,
        "anlass": e.anlass, "datum": f"{e.datum:%d.%m.%Y}", "uhrzeit": e.uhrzeit, "ort": e.ort,
        "antwort_bis": f"{e.letzter_tag:%d.%m.%Y}", "tafel": TafelEinstellungen.laden().name,
    }  # fmt: skip


def _knopf(adresse: str, text: str, farbe: str) -> str:
    return (f'<a href="{escape(adresse)}" style="display:inline-block;padding:12px 22px;'
            f"margin:0 8px 8px 0;border-radius:6px;background:{farbe};color:#ffffff;"
            f'font-weight:bold;text-decoration:none">{escape(text)}</a>')  # fmt: skip


def mail_fuer(e: Einladung, g: Gast, basis: str, erinnerung: bool = False):
    """(Betreff, Klartext, HTML, Bilder) der Mail an einen Gast."""
    from django.utils.formats import date_format

    from apps.serienbriefe import gestaltung, grafiken
    from apps.serienbriefe.empfaenger import Empfaenger, einsetzen

    werte, adresse = _werte(e, g), link(basis, g)
    betreff = einsetzen(e.betreff, Empfaenger("", g.name, []), werte)
    if erinnerung:
        betreff = f"Erinnerung: {betreff}"
    text = gestaltung.einsetzen(e.text, werte)
    angaben = [("Was", e.anlass), ("Wann", date_format(e.datum, "l, j. F Y"))]
    if e.uhrzeit:
        angaben.append(("Uhrzeit", e.uhrzeit))
    if e.ort:
        angaben.append(("Wo", e.ort))
    erinnern = ERINNERUNG_DU if e.du else ERINNERUNG
    bitte = "Bitte antworte" if e.du else "Bitte antworten Sie"
    bitte += f" bis zum {e.letzter_tag:%d.%m.%Y}:"
    bestaetigen = "du deine Antwort bestätigst" if e.du else "Sie Ihre Antwort bestätigen"
    # Die Mail kann weitergeleitet werden: Für wen der Link gilt, steht groß über den Knöpfen
    fuer = f"Der Link gehört zu {g.name}: Wer darüber antwortet, antwortet für {g.name}."
    html = "".join([
        f"<p><strong>{escape(erinnern)}</strong></p>" if erinnerung else "",
        text,
        '<table role="presentation" cellpadding="0" cellspacing="0" style="margin:20px 0;'
        'background:#f5f6f4;border-radius:6px;width:100%">',
        *(f'<tr><td style="padding:6px 14px;width:70px;color:#5b6660;vertical-align:top">{k}</td>'
          f'<td style="padding:6px 14px;font-weight:bold">{escape(w)}</td></tr>'
          for k, w in angaben),
        '</table><p style="margin:0 0 4px;color:#5b6660">Einladung für</p>'
        '<p style="margin:0 0 16px;font-size:22px;line-height:1.3;font-weight:bold">'
        f"{escape(g.name)}</p><p>{escape(bitte)}</p><p>",
        _knopf(f"{adresse}?antwort=ja", "Ich komme", "#1a7f37"),
        _knopf(f"{adresse}?antwort=nein", "Ich komme nicht", "#5b6660"),
        f'</p><p style="font-size:13px;color:#5b6660">Der Knopf öffnet eine Seite, auf der '
        f"{bestaetigen}. {escape(fuer)}</p>",
    ])  # fmt: skip
    klartext = "\n\n".join(t for t in [
        erinnern if erinnerung else "", gestaltung.mail_text(text).strip(),
        "\n".join(f"{k}: {w}" for k, w in angaben), f"Einladung für: {g.name}",
        f"{bitte}\n{adresse}", fuer,
    ] if t)  # fmt: skip
    ganz, bilder = mail.gestaltet(html, betreff, zusatz="Einladung")
    ganz, grafik = grafiken.fuer_mail(ganz)
    return betreff[:200], klartext, ganz, [*bilder, *grafik]


def vorschau(e: Einladung, basis: str) -> tuple[str, str]:
    betreff, _, ganz, _ = mail_fuer(e, beispiel(e), basis)
    return betreff, ganz


def testmail(e: Einladung, an: str, basis: str) -> None:
    """Die Einladung mit einem erfundenen Gast an eine einzelne Adresse; die Links sind nicht
    echt."""
    if not an:
        raise VersandFehler("An Ihrem Konto steht keine E-Mail-Adresse.")
    betreff, text, ganz, bilder = mail_fuer(e, beispiel(e), basis)
    try:
        mail.senden(f"[Test] {betreff}"[:200], text, [an], html=ganz, bilder=bilder, art="test")
    except mail.MailFehler as fehler:
        raise VersandFehler(str(fehler)) from fehler


def portion(e: Einladung) -> int:
    """So viele Mails je Lauf (alle fünf Minuten), damit es je Stunde nicht mehr werden."""
    return max(e.je_stunde // 12, 1)


def einladen(e: Einladung, von: str, basis: str) -> int:
    """Schickt die Einladung an alle Gäste mit E-Mail-Adresse, die sie noch nicht bekommen haben.
    Die erste Portion geht gleich hinaus; liefert, wie viele Mails das waren."""
    return _starten(e, von, basis, M.EINLADUNG)


def erinnern(e: Einladung, von: str, basis: str) -> int:
    """Erinnert alle Eingeladenen, die noch nicht geantwortet haben."""
    return _starten(e, von, basis, M.ERINNERUNG)


def _starten(e: Einladung, von: str, basis: str, was: str) -> int:
    if spiegel.aktiv():
        raise VersandFehler(spiegel.STILL)
    with transaction.atomic():
        e = Einladung.objects.select_for_update().get(pk=e.pk)
        if not e.antwort_offen:
            raise VersandFehler("Die Frist für die Antworten ist vorbei. Ändern Sie zuerst Tag "
                                "oder „Antwort bis“.")  # fmt: skip
        wer = gaeste.nicht_eingeladen(e) if was == M.EINLADUNG else gaeste.erinnerbar(e)
        if not wer.update(mail=was, fehler=""):
            raise VersandFehler("Es gibt niemanden, der diese Mail noch bekommen kann.")
        e.stand, e.hinweis, e.basis = Einladung.Stand.LAEUFT, "", basis[:200]
        e.erstellt_von = e.erstellt_von or von[:150]
        e.save(update_fields=["stand", "hinweis", "basis", "erstellt_von"])
    return portion_senden(e)


def portion_senden(e: Einladung) -> int:
    """Schickt die nächste Portion. Wer inzwischen geantwortet hat, bekommt nichts mehr. Nach drei
    Fehlern hintereinander hält der Versand an – der Grund steht an der Einladung."""
    if e.stand != Einladung.Stand.LAEUFT:
        return 0
    if not e.antwort_offen:  # zu spät: niemand könnte mehr antworten
        e.gaeste.exclude(mail=M.KEINE).update(mail=M.KEINE)
        _stand(e, Einladung.Stand.FERTIG, "Die Frist für die Antworten war vorbei; die übrigen "
                                          "Mails wurden nicht gesendet.")  # fmt: skip
        return 0
    gesendet, hintereinander, schluessel = 0, 0, []
    for g in list(e.gaeste.exclude(mail=M.KEINE).order_by("pk")[: portion(e)]):
        was = g.mail
        # erst beanspruchen, dann senden: zwei Läufe zugleich schicken nie dieselbe Mail doppelt
        if not Gast.objects.filter(pk=g.pk, mail=was).update(mail=M.KEINE):
            continue
        g.refresh_from_db()
        if g.antwort or not g.email:
            continue
        betreff, text, ganz, bilder = mail_fuer(e, g, e.basis, was == M.ERINNERUNG)
        try:
            mail.senden(betreff, text, [g.email], html=ganz, bilder=bilder, art="gaeste")
        except mail.MailFehler as fehler:
            Gast.objects.filter(pk=g.pk).update(fehler=str(fehler)[:300])
            hintereinander += 1
            if hintereinander >= FEHLER_HINTEREINANDER:
                _stand(e, Einladung.Stand.ANGEHALTEN,
                       f"Angehalten nach {hintereinander} Fehlern: {fehler}")  # fmt: skip
                break
            continue
        hintereinander = 0
        feld = "eingeladen_am" if was == M.EINLADUNG else "erinnert_am"
        Gast.objects.filter(pk=g.pk).update(**{feld: timezone.now(), "fehler": ""})
        gesendet += 1
        if g.adresse_id:
            schluessel.append(f"a:{g.adresse_id}")
        elif g.kundennummer:
            schluessel.append(f"k:{g.kundennummer}")
    if e.stand == Einladung.Stand.LAEUFT and not e.gaeste.exclude(mail=M.KEINE).exists():
        _stand(e, Einladung.Stand.FERTIG, "")
    if gesendet:
        _in_versaende(e, gesendet, schluessel)
    return gesendet


def _stand(e: Einladung, stand: str, hinweis: str) -> None:
    e.stand, e.hinweis = stand, hinweis[:300]
    e.save(update_fields=["stand", "hinweis"])


def _in_versaende(e: Einladung, gesendet: int, schluessel: list[str]) -> None:
    """Eine Zeile in der Liste „Versände“ der Serienbriefe, die mit jeder Portion wächst."""
    from apps.serienbriefe import versand
    from apps.serienbriefe.models import Versand

    versand.eintragen(
        art=Versand.Art.EMAIL, von=e.erstellt_von, name="Einladung mit Antwort",
        betreff=e.betreff, auswahl=f"Gäste · {e}"[:300], mail_art="gaeste",
        kennung=f"einladung-antwort:{e.pk}", anzahl=gesendet, schluessel=schluessel,
    )  # fmt: skip


def faellige_senden() -> int:
    """Für den Befehl ``benachrichtigungen_senden`` (alle fünf Minuten)."""
    return sum(portion_senden(e) for e in Einladung.objects.filter(stand=Einladung.Stand.LAEUFT))


def anhalten(e: Einladung) -> None:
    Einladung.objects.filter(pk=e.pk, stand=Einladung.Stand.LAEUFT).update(
        stand=Einladung.Stand.ANGEHALTEN, hinweis="Von Hand angehalten."
    )


def fortsetzen(e: Einladung) -> None:
    Einladung.objects.filter(pk=e.pk, stand=Einladung.Stand.ANGEHALTEN).update(
        stand=Einladung.Stand.LAEUFT, hinweis=""
    )
