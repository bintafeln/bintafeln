"""Beschreibung des Moduls für den Modulrahmen (ADR 0049, ADR 0187). Ohne Datenbankzugriff."""

from apps.core.benachrichtigung import Art
from apps.core.module import Modul


def menue(eintrag):
    return [
        # Hauptbereich „Finanzen“ (ADR 0208): Konten und Buchungen neben den Spenden
        ("Finanzen/Konten", [
            ("bank.umsaetze", eintrag("Kontoumsätze", "bank:umsaetze")),
            ("bank.umsaetze", eintrag("Rechnungen und Belege", "bank:rechnungen")),
            ("bank.kasse", eintrag("Umsätze aus Datei einlesen", "bank:einlesen")),
            ("personal.sehen", eintrag("Personalkosten", "bank:personalkosten")),
            ("bank.lastschriften", eintrag("Lastschriften", "bank:lastschriften")),
            ("bank.datev", eintrag("DATEV-Export", "bank:datev")),
            ("bank.finanzbericht", eintrag("Finanzbericht", "bank:finanzbericht")),
        ]),
        ("Einstellungen/Finanzen", [
            ("bank.umsaetze", eintrag("Kontoumsätze", "bank:einstellungen")),
            ("bank.umsaetze", eintrag("Kategorien der Kontoumsätze", "bank:kategorien")),
            ("bank.umsaetze", eintrag("Zuletzt entschieden", "bank:zuletzt")),
            ("bank.kasse", eintrag("Konten ohne Bank", "bank:kassen")),
            ("bank.datev", eintrag("DATEV-Export", "bank:datev_einstellungen")),
            ("bank.datev", eintrag("DATEV-Konten", "bank:datev_konten")),
        ]),
    ]  # fmt: skip


def mein_konto(request):
    """Kachel auf „Mein Konto“: die eigenen Bankzugänge – nur dort werden sie eingetragen,
    geändert und gelöscht."""
    from django.template.loader import render_to_string

    from apps.bank.models import Bankzugang
    from apps.konten import rollen

    if not rollen.hat_recht(request.user, "bank.zugang"):
        return ""
    zugaenge = Bankzugang.objects.filter(benutzer=request.user)
    return render_to_string("bank/_mein_konto.html", {"zugaenge": zugaenge}, request=request)


def auskunft_adresse(adresse, pdf):
    from apps.bank.models import Lastschriftposten

    posten = Lastschriftposten.objects.filter(adresse=adresse).select_related("lauf")
    if not posten:
        return
    pdf.ueberschrift("Lastschriften")
    pdf.tabelle(["Fällig am", "Betrag", "Verwendungszweck", "Mandatsreferenz", "Stand"], [
        [f"{p.lauf.faellig_am:%d.%m.%Y}", f"{p.betrag:.2f} €".replace(".", ","), p.zweck,
         p.mandatsreferenz, p.lauf.get_stand_display()]
        for p in posten.order_by("lauf__faellig_am")
    ], breiten=[0.15, 0.13, 0.4, 0.17, 0.15], rechts=(1,))  # fmt: skip


def personal_seite(request, person, jahr):
    """Personalkosten der Person im Jahr auf ihrer Seite unter „Verträge & Zeiten“ (ADR 0201)."""
    from django.template.loader import render_to_string

    from apps.bank import personalkosten

    if not personalkosten.darf(request.user):
        return ""
    return render_to_string("bank/_personal_seite.html", {
        "jahr": jahr, "daten": personalkosten.uebersicht(jahr, person),
        "monate": ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov",
                   "Dez"],
    }, request=request)  # fmt: skip


def anleitung(request):
    """Teil B der Betriebsanleitung: welche Zugänge es gibt und wem sie gehören – ohne
    Anmeldename, Kundennummer oder PIN (ADR 0213)."""
    from apps.bank import dienst
    from apps.bank.models import Bankkonto, Bankzugang

    zeilen = [("Bank-Dienst auf dem Server", "eingeschaltet" if dienst.verfuegbar()
               else "nicht eingeschaltet")]  # fmt: skip
    for z in Bankzugang.objects.select_related("benutzer").order_by("name", "pk"):
        wem = z.benutzer.get_full_name() or z.benutzer.get_username()
        art = "PayPal" + (" (Sandbox)" if z.sandbox else "") if z.paypal else (
            f"Bankleitzahl {z.blz}, FinTS-Adresse {z.adresse}")  # fmt: skip
        zeilen.append((f"Zugang „{z.name}“", f"{art}; persönlicher Zugang von {wem}; "
                       f"{'Abruf jede Nacht' if z.naechtlich else 'Abruf von Hand'}"))  # fmt: skip
    ohne = Bankkonto.objects.filter(zugang__isnull=True).values_list("bezeichnung", flat=True)
    if ohne:
        zeilen.append(("Konten ohne Bank", ", ".join(ohne)))
    return [("Bank und PayPal", zeilen)]


def spende_seite(request, spende):
    """Auf der Seite einer Spende: der Kontoumsatz, aus dem sie stammt, mit Verwendungszweck – und
    die Anschrift, die darin steht, zum Eintragen beim Spender (ADR 0211)."""
    from django.template.loader import render_to_string

    from apps.bank import spenden as bankspenden
    from apps.konten import rollen

    if not rollen.hat_recht(request.user, "bank.umsaetze"):
        return ""
    umsaetze = list(spende.kontoumsaetze.select_related("konto").order_by("datum", "pk"))
    # Spende als Teil eines aufgeteilten Umsatzes (ADR 0247): der Umsatz mit seinem ganzen Betrag
    for teil in spende.umsatzteile.select_related("umsatz__konto"):
        teil.umsatz.davon = teil.betrag
        umsaetze.append(teil.umsatz)
    if not umsaetze:
        return ""
    for u in umsaetze:
        gefunden = bankspenden.anschrift_im_zweck(u.zweck)
        u.anschrift = (
            gefunden if bankspenden.anschrift_weicht_ab(spende.adresse, gefunden) else None
        )
    return render_to_string("bank/_spende_seite.html", {
        "spende": spende, "umsaetze": umsaetze,
        "darf_adresse": rollen.hat_recht(request.user, "adressen.bearbeiten")
        and rollen.hat_recht(request.user, "spenden.erfassen"),
    }, request=request)  # fmt: skip


def auskunft_mitarbeiter(benutzer, pdf):
    from apps.bank.models import Abruf, Bankzugang, Personalposten

    posten = Personalposten.objects.filter(person=benutzer).select_related("umsatz__kategorie")
    if posten.exists():
        pdf.ueberschrift("Personalkosten aus den Kontoumsätzen")
        pdf.tabelle(["Datum", "Kategorie", "Betrag"], [
            [f"{p.umsatz.datum:%d.%m.%Y}", str(p.umsatz.kategorie or "–"),
             f"{-p.betrag:.2f} €".replace(".", ",")]
            for p in posten.order_by("umsatz__datum")
        ], breiten=[0.25, 0.5, 0.25], rechts=(2,))  # fmt: skip
    zugaenge = Bankzugang.objects.filter(benutzer=benutzer)
    abrufe = Abruf.objects.filter(zugang__benutzer=benutzer)
    if not zugaenge.exists():
        return
    pdf.ueberschrift("Bankzugang für Kontoumsätze")
    for z in zugaenge:
        if z.paypal:
            zugang = (f"{z.name}: PayPal{' (Sandbox)' if z.sandbox else ''}, Client-ID "
                      f"{z.anmeldename}, Secret verschlüsselt gespeichert, ")  # fmt: skip
        else:
            pin = "PIN verschlüsselt gespeichert" if z.pin_gespeichert else "PIN nicht gespeichert"
            zugang = f"{z.name}: Bankleitzahl {z.blz}, Anmeldename {z.anmeldename}, {pin}, "
        pdf.absatz(
            zugang + f"{'Abruf jede Nacht' if z.naechtlich else 'Abruf von Hand'}, "
            f"{z.konten.count()} Konto/Konten für den Abruf gewählt "
            f"(geändert am {z.geaendert_am:%d.%m.%Y})."
        )
    if abrufe.exists():
        pdf.tabelle(["Gestartet am", "Zugang", "Ergebnis"],
                    [[f"{a.gestartet_am:%d.%m.%Y %H:%M}", a.zugang_name, a.get_stand_display()]
                     for a in abrufe],
                    breiten=[0.3, 0.4, 0.3])  # fmt: skip


def _hat_zugang(benutzer) -> bool:
    from apps.konten import rollen

    return rollen.hat_recht(benutzer, "bank.zugang")


def monitorinhalte():
    """Der Finanzbericht kann vorübergehend auf einem Kundenmonitor laufen (ADR 0269)."""
    from django.urls import reverse

    from apps.bank import views_finanzbericht
    from apps.core.module import Monitorinhalt

    return [Monitorinhalt(
        kennung="bank.finanzbericht", titel="Finanzbericht", recht="bank.finanzbericht",
        seite=views_finanzbericht.auf_monitor, parameter=("jahr",),
        zurueck=lambda daten: reverse("bank:finanzbericht_zeigen") + (
            f"?jahr={daten['jahr']}" if daten.get("jahr") else ""),
    )]  # fmt: skip


def versammlung(request, tag):
    """Abschnitt auf der Seite „Jahreshauptversammlung“: der Finanzbericht des Vorjahres als
    Präsentation (ADR 0263) – nur mit dem Recht dazu."""
    from django.template.loader import render_to_string

    from apps.konten import rollen

    if not rollen.hat_recht(request.user, "bank.finanzbericht"):
        return ""
    return render_to_string("bank/_versammlung.html", {"jahr": tag.year - 1}, request=request)


def schnellzugriff(request):
    """Knöpfe im „Schnellzugriff“ der Startseite: „Bar buchen“ in ein Konto ohne Bank (z. B. die
    Barkasse) für alle, die dort buchen dürfen – je Konto ein Knopf; dazu „Spende buchen“ (weiter
    zur Zuwendungsbestätigung) für alle, die Spenden erfassen und bestätigen dürfen."""
    from django.urls import reverse

    from apps.bank import kasse
    from apps.core.module import Knopf
    from apps.konten import rollen

    knoepfe = []
    if all(rollen.hat_recht(request.user, r) for r in ("bank.umsaetze", "bank.kasse")):
        konten = list(kasse.konten())
        for k in konten:
            text = "💶 Bar buchen" + (f": {k}" if len(konten) > 1 else "")
            knoepfe.append(Knopf(text, reverse("bank:kasse_buchung", args=[k.pk])))
    if all(rollen.hat_recht(request.user, r) for r in ("spenden.erfassen", "spenden.bestaetigen")):
        knoepfe.append(Knopf("🧾 Spende buchen", reverse("spenden:neu") + "?bestaetigung=1",
                             "start-spende-buchen"))  # fmt: skip
    return knoepfe


MODUL = Modul(
    kennung="bank",
    titel="Kontoumsätze",
    beschreibung="Holt die Umsätze der Konten der Tafel bei der Bank ab – von Hand oder jede "
    "Nacht –, damit Spenden daraus übernommen werden können. Jede Person richtet dafür ihren "
    "eigenen Online-Banking-Zugang ein und wählt die Konten; andere sehen und nutzen ihn nicht. "
    "Braucht den zusätzlichen Dienst „bank“ auf dem Server.",
    app_label="bank",
    pfade=("/bank/",),
    rechte=(
        ("bank.umsaetze", "Kontoumsätze sehen und bearbeiten",
         "Die abgeholten Umsätze der gewählten Konten sehen, als erledigt übergehen und die "
         "Einstellungen dazu ändern. In den Umsätzen stehen Namen und Verwendungszwecke."),
        ("bank.lastschriften", "Lastschriften erstellen und einreichen",
         "Zahler mit Lastschriftmandat wählen, Beträge festlegen und die Lastschriften über den "
         "eigenen Bankzugang bei der Bank einreichen. Zieht Geld von fremden Konten ein – nur "
         "für Kasse und Vorstand."),
        ("bank.kasse", "Konten ohne Bank führen (z. B. Barkasse)",
         "Ein Konto ohne Bank anlegen, Buchungen von Hand eintragen, ändern und aus einer Tabelle "
         "einlesen, Belege ablegen und den gezählten Bestand eintragen. Zunächst nur für den "
         "Admin."),
        ("bank.zugang", "Eigenen Bankzugang einrichten und abrufen",
         "Den eigenen Online-Banking-Zugang eintragen, Konten wählen und Umsätze abrufen. Jedes "
         "Konto sieht und nutzt nur seinen eigenen Zugang. Gedacht für Vorstand und Kasse."),
        ("bank.datev", "DATEV-Export erstellen",
         "Die Einstellungen für das Steuerbüro (Berater- und Mandantennummer, Konten, Sphären) "
         "ändern und alle Buchungen eines Zeitraums als DATEV-Datei herunterladen. Die Datei "
         "enthält Namen und Verwendungszwecke. Zunächst nur für den Admin."),
        ("bank.finanzbericht", "Finanzbericht zeigen",
         "Den Finanzbericht eines Jahres als Präsentation zeigen, z. B. für die "
         "Jahreshauptversammlung: Einnahmen und Ausgaben nur als Summen je Kategorie, dazu die "
         "Kontostände – keine einzelnen Buchungen oder Namen. Zunächst nur für den Admin."),
    ),
    hilfe_teil="Finanzen",
    kapitel=(("bank", "Kontoumsätze", ("bank.umsaetze", "bank.zugang", "bank.lastschriften",
                                      "bank.kasse", "bank.datev",
                                      "bank.finanzbericht")),),  # fmt: skip
    menue=menue,
    auskunft_mitarbeiter=auskunft_mitarbeiter,
    personal_seite=personal_seite,
    anleitung=anleitung,
    spende_seite=spende_seite,
    auskunft_adresse=auskunft_adresse,
    mein_konto=mein_konto,
    schnellzugriff=schnellzugriff,
    versammlung=versammlung,
    monitorinhalte=monitorinhalte,
    sicherung_bereich="adressen",
    benachrichtigungen=(
        Art("bank_freigabe", "Kontoumsätze: neue Freigabe in der Banking-App nötig",
            "Der automatische Abruf ruht, bis Sie den Abruf einmal selbst starten und freigeben.",
            fuer=_hat_zugang, nie_erlaubt=False,
            wann="Wenn die Bank beim automatischen Abruf eine neue Freigabe verlangt.",
            an="die Person, der der Bankzugang gehört"),
    ),
)  # fmt: skip
