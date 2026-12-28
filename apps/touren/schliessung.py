"""Touren bei einer Schließzeit (ADR 0234, ADR 0275).

Hält eine Tour an einer Station, die geschlossen hat, legt die Tafel bei der Schließzeit je Tour
fest, was passiert: die ganze Tour fällt aus oder nur der Halt entfällt. Ohne Wahl fährt die Tour
wie immer. Schließzeiten gibt es zweierlei, hier gelten beide gleich:

- die einer Ausgabestelle der Tafel (``ausgabe.Schliesszeit``, gepflegt im Kern) und
- die einer anderen Station, z. B. einer belieferten Einrichtung (``StationsSchliesszeit``).

Was an einem Tag gilt, sagt nur ``_soll()``: Eine Tour fällt nur aus, wenn an dem Tag **alle**
Stellen geschlossen sind, die sie beliefert (Ausgabestellen und Einrichtungen) – dann gäbe es
nichts mehr abzuladen. „Tour fällt aus“ bei einer Schließzeit allein streicht sie also nicht,
solange sie an dem Tag noch einer anderen Stelle Ware bringt: Bis dahin entfällt nur der Halt.
Beliefert sie nur eine Stelle, fällt sie nur mit „Tour fällt aus“ aus (mit „nur dieser Halt
entfällt“ fährt sie weiter zum Abholen).

- Fällt eine Tour aus dem Fahrerplan aus, steht sie dort an jedem betroffenen Tag als gestrichen
  (``apps.fahrdienst.streichung``); der Fahrdienst benachrichtigt die Mannschaft. Ändert sich
  eine Schließzeit, gleicht ``abgleichen()`` ab.
- Eigene Touren (ohne Fahrerplan) und entfallende Halte meldet dieses Modul selbst
  (``benachrichtigen()``): bis zu 14 Tage vorher und am Vortag, per Push.
"""

import datetime as dt

from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from apps.touren import ablauf
from apps.touren.models import SchliessTour, Station, StationsSchliesszeit, Tour

GANZ, HALT, FAEHRT = SchliessTour.Art.GANZ, SchliessTour.Art.HALT, SchliessTour.Art.FAEHRT
VORLAUF_TAGE = 14
TAGSUEBER = (8, 20)
HOECHSTENS_TAGE = 400  # eine Schließzeit über mehr als ein Jahr betrachtet niemand je Tag
# Stationen, an denen die Tafel abliefert – sind sie alle zu, hat die Tour nichts abzuladen
BELIEFERT = (Station.Art.AUSGABESTELLE, Station.Art.EINRICHTUNG)
# Kennung an einer Streichung im Fahrerplan, die von hier kommt (und von hier aufgehoben wird)
QUELLE = "touren.schliessung"


def _der_station(zeit) -> bool:
    return isinstance(zeit, StationsSchliesszeit)


def station_von(zeit) -> Station | None:
    """Die geschlossene Station – bei einer Ausgabestelle deren Station (ADR 0171)."""
    if _der_station(zeit):
        return zeit.station
    return Station.objects.filter(ausgabestelle_id=zeit.ausgabestelle_id).first()


def grund(zeit) -> str:
    zusatz = f" ({zeit.bezeichnung})" if zeit.bezeichnung else ""
    wer = zeit.station if _der_station(zeit) else zeit.ausgabestelle
    return f"{wer} geschlossen{zusatz}"


def _ueber_fahrerplan(tour: Tour) -> bool:
    return bool(tour.fahrdienst_tour_id and not tour.datum and ablauf._fahrdienst_an())


def _haelt(halt, tag: dt.date) -> bool:
    tage_ = ablauf.wochentage(halt.wochentage)
    return not tage_ or ablauf.kuerzel(tag) in tage_


def _tage_der_zeit(zeit) -> list[dt.date]:
    anzahl = min((zeit.bis - zeit.von).days + 1, HOECHSTENS_TAGE)
    return [zeit.von + dt.timedelta(days=i) for i in range(max(anzahl, 0))]


def _gilt(zeit, tag: dt.date) -> bool:
    """Eine unterwegs gemeldete Schließzeit ändert den Tag der Meldung nicht mehr: Die Touren
    dieses Tages sind schon unterwegs und fahren wie geplant (ADR 0275, Nachtrag)."""
    gemeldet = getattr(zeit, "gemeldet_am", None)
    return gemeldet is None or tag > gemeldet


def tage(zeit, tour: Tour, station: Station | None = None) -> list[dt.date]:
    """Die Tage der Schließzeit, an denen die Tour fährt und dabei an der Station hält."""
    station = station or station_von(zeit)
    if station is None:
        return []
    halte = [h for h in tour.halte.all() if h.station_id == station.pk]
    if not halte:
        return []
    return [tag for tag in _tage_der_zeit(zeit)
            if _gilt(zeit, tag) and ablauf.faehrt_am(tour, tag)
            and any(_haelt(h, tag) for h in halte)]  # fmt: skip


def _beliefert(tour: Tour, tag: dt.date | None = None) -> set[int]:
    """Die Stationen der Tour, an denen abgeliefert wird (an dem Tag oder überhaupt)."""
    return {h.station_id for h in tour.halte.select_related("station")
            if h.station.art in BELIEFERT and (tag is None or _haelt(h, tag))}  # fmt: skip


def vorschlag(tour: Tour, station: Station) -> str:
    """Was ohne gespeicherte Wahl ausgewählt ist. Schließt eine Station (Markt, Einrichtung),
    entfällt nur der Halt – die Tour fährt. Schließt eine Ausgabestelle: „fällt aus“, wenn die Tour
    nur diese eine Stelle beliefert, sonst entfällt auch dort nur der Halt."""
    if not station.ausgabestelle_id:
        return HALT
    return GANZ if _beliefert(tour) == {station.pk} else HALT


def betroffene(zeit) -> list[dict]:
    """Die Touren, die in der Schließzeit an der Station halten: je Tour die Tage, die
    gespeicherte Wahl (oder None) und was ausgewählt angezeigt wird (``vorschlag()``)."""
    station = station_von(zeit)
    if station is None:
        return []
    gespeichert = {st.tour_id: st for st in zeit.touren.all()}
    zeilen = []
    touren = (Tour.objects.filter(aktiv=True, halte__station=station).distinct()
              .select_related("fahrdienst_tour").prefetch_related("halte"))  # fmt: skip
    for tour in touren:
        liste = tage(zeit, tour, station)
        if not liste:
            continue
        st = gespeichert.get(tour.pk)
        zeilen.append({"tour": tour, "tage": liste, "gespeichert": st,
                       "wahl": st.art if st else vorschlag(tour, station),
                       "stand": _stand(st, tour, liste),
                       "fahrerplan": _ueber_fahrerplan(tour)})  # fmt: skip
    return sorted(zeilen, key=lambda z: z["tour"].name.lower())


def speichern(zeit, wahl: dict, von: str = "") -> int:
    """Die Wahl je Tour übernehmen (``{tour_pk: "ganz" | "halt" | "faehrt"}``) und den Fahrerplan
    abgleichen. Ergebnis: Zahl der Touren, die ausfallen oder einen Halt verlieren."""
    feld = "stationszeit" if _der_station(zeit) else "schliesszeit"
    for z in betroffene(zeit):
        tour, st = z["tour"], z["gespeichert"]
        art = wahl.get(tour.pk, FAEHRT)
        if art not in (GANZ, HALT, FAEHRT):
            art = FAEHRT
        if st is None:
            SchliessTour.objects.create(tour=tour, art=art, **{feld: zeit})
        elif st.art != art:
            # neu gewählt: die Mannschaft erfährt es neu
            st.art, st.gemeldet_am, st.erinnert_bis = art, None, None
            st.save()
    abgleichen(zeit, von)
    return zeit.touren.exclude(art=FAEHRT).count()


def _wahlen(tour: Tour, tag: dt.date) -> list[tuple[SchliessTour, Station]]:
    """Was an dem Tag für die Tour gewählt ist (ohne „fährt normal“), je mit der Station."""
    offen = (SchliessTour.objects.filter(tour=tour).exclude(art=FAEHRT)
             .filter(Q(schliesszeit__von__lte=tag, schliesszeit__bis__gte=tag)
                     | Q(stationszeit__von__lte=tag, stationszeit__bis__gte=tag))
             .select_related("schliesszeit__ausgabestelle", "stationszeit__station"))  # fmt: skip
    ergebnis = []
    for st in offen:
        if not _gilt(st.zeit, tag):
            continue
        station = station_von(st.zeit)
        if station is not None and any(
            h.station_id == station.pk and _haelt(h, tag) for h in tour.halte.all()
        ):
            ergebnis.append((st, station))
    return ergebnis


def _soll(tour: Tour, tag: dt.date) -> tuple[str, object]:
    """Fällt die Tour an dem Tag wegen der Schließzeiten aus? (Grund, Schließzeit der
    Ausgabestelle oder None) – ohne Ausfall ("", None)."""
    if not ablauf.faehrt_am(tour, tag):
        return "", None
    wahlen = _wahlen(tour, tag)
    zu = {station.pk: st for st, station in wahlen}
    beliefert = _beliefert(tour, tag)
    if not beliefert <= set(zu):
        return "", None  # sie bringt an dem Tag noch jemandem Ware: höchstens Halte entfallen
    ganz = [st for st, _ in wahlen if st.art == GANZ]
    if len(beliefert) >= 2:
        gruende = sorted(grund(zu[pk].zeit) for pk in beliefert)
        zeit = ganz[0].zeit if ganz else None
        return "; ".join(gruende)[:200], (None if zeit is None or _der_station(zeit) else zeit)
    if ganz:
        zeit = ganz[0].zeit
        return grund(zeit), (None if _der_station(zeit) else zeit)
    return "", None


def ausfalltage(tour: Tour, tage_: list[dt.date]) -> list[dt.date]:
    """Die Tage aus der Liste, an denen die Tour wirklich ausfällt (``_soll()``)."""
    return [tag for tag in tage_ if _soll(tour, tag)[0]]


def _stand(st: SchliessTour | None, tour: Tour, tage_: list[dt.date]) -> str:
    """Was die gespeicherte Wahl an den betroffenen Tagen bewirkt – für Liste und Maske."""
    if st is None:
        return ""
    if st.art == FAEHRT:
        return "fährt normal"
    aus = len(ausfalltage(tour, tage_))
    if aus == len(tage_):
        return "fällt aus"
    if st.art == HALT and not aus:
        return "ohne diesen Halt"
    if not aus:
        return (
            "ohne diesen Halt – fällt erst aus, wenn auch die anderen belieferten Stellen zu sind"
        )
    return f"fällt an {aus} von {len(tage_)} Tagen aus, sonst ohne diesen Halt"


def _aus_schliessung(s) -> bool:
    return bool(s.schliesszeit_id or s.quelle == QUELLE)


def _plan_abgleichen(tour: Tour, tage_, von: str = "") -> None:
    """Den Fahrerplan für diese Tour nachziehen: an den genannten Tagen und überall, wo sie
    wegen einer Schließzeit gestrichen ist. Von Hand gestrichene Tage bleiben unberührt."""
    if not _ueber_fahrerplan(tour):
        return
    from apps.ausgabe.models import Schliesszeit
    from apps.fahrdienst import streichung
    from apps.fahrdienst.models import Streichung

    vorhanden = {s.datum: s for s in Streichung.objects.filter(tour_id=tour.fahrdienst_tour_id)}
    pruefen = set(tage_) | {d for d, s in vorhanden.items() if _aus_schliessung(s)}
    for tag in sorted(pruefen):
        text, zeit = _soll(tour, tag)
        s = vorhanden.get(tag)
        if text and s is None:
            streichung.streichen(
                tour.fahrdienst_tour,
                tag,
                text,
                von or "Schließzeit",
                schliesszeit=zeit if isinstance(zeit, Schliesszeit) else None,
                quelle=QUELLE,
            )
        elif not text and s is not None and _aus_schliessung(s):
            streichung.aufheben(s)
            s.delete()


def abgleichen(zeit, von: str = "") -> None:
    """Touren aus dem Fahrerplan stehen dort an jedem Tag als gestrichen, an dem sie ausfallen –
    nicht mehr betroffene Tage werden wieder frei (z. B. kürzere Schließzeit)."""
    if not ablauf._fahrdienst_an():
        return
    tage_ = _tage_der_zeit(zeit)
    for st in zeit.touren.select_related("tour__fahrdienst_tour"):
        _plan_abgleichen(st.tour, tage_, von)


def nach_speichern(sender, instance, created=False, raw=False, **kwargs) -> None:
    """Signal: eine geänderte Schließzeit (andere Tage) gleicht den Fahrerplan neu ab."""
    if raw or created:
        return
    if instance.touren.exists():
        abgleichen(instance)


def vor_loeschen(sender, instance, **kwargs) -> None:
    """Signal: merken, welche Touren die Schließzeit betraf – danach gibt es die Wahl nicht mehr."""
    instance._touren_abgleich = [st.tour for st in instance.touren.select_related("tour")]


def nach_loeschen(sender, instance, **kwargs) -> None:
    """Signal: ohne die Schließzeit fährt die Tour wieder – außer eine andere streicht sie."""
    if not ablauf._fahrdienst_an():
        return
    for tour in getattr(instance, "_touren_abgleich", []):
        if Tour.objects.filter(pk=tour.pk).exists():
            _plan_abgleichen(tour, _tage_der_zeit(instance))


def gestrichen(tour: Tour, datum: dt.date) -> str:
    """Fährt die Tour an dem Tag nicht? Dann der Grund, sonst "". Bei einer Tour aus dem
    Fahrerplan entscheidet die Streichung dort (auch von Hand gestrichen)."""
    if _ueber_fahrerplan(tour):
        from apps.fahrdienst.models import Streichung

        s = Streichung.objects.filter(tour_id=tour.fahrdienst_tour_id, datum=datum).first()
        return (s.grund or "Tour gestrichen") if s else ""
    return _soll(tour, datum)[0]


def entfallend(tour: Tour, datum: dt.date) -> dict[int, str]:
    """Halte, die an dem Tag entfallen: {Station: Grund}."""
    return {station.pk: grund(st.zeit) for st, station in _wahlen(tour, datum)}


# --- Unterwegs gemeldet -------------------------------------------------------------------------

ART = "touren_schliesszeit"


class SchliessFehler(Exception):
    """Die Meldung lässt sich nicht eintragen; der Text ist für die Person, die meldet."""


NACHTRAG_TAGE = 7  # so lange nach der Fahrt kann die Mannschaft noch melden, was sie vergessen hat


def meldetag(tag: dt.date, heute: dt.date | None = None) -> bool:
    """Liegt der Tag der Tour so, dass ihre Mannschaft noch melden kann? Heute oder bis zu
    ``NACHTRAG_TAGE`` zurück – nie für einen kommenden Tag."""
    heute = heute or timezone.localdate()
    return heute - dt.timedelta(days=NACHTRAG_TAGE) <= tag <= heute


def darf_melden(benutzer, tour: Tour, station: Station, tag: dt.date | None = None) -> bool:
    """Melden kann, wer an dem Tag auf dieser Tour fährt oder gefahren ist (heute oder bis zu
    ``NACHTRAG_TAGE`` zurück) – für eine Station der Tour, die keine Ausgabestelle ist (deren
    Schließzeiten führt die Verwaltung)."""
    from apps.touren import start

    tag = tag or timezone.localdate()
    return (not station.ausgabestelle_id and meldetag(tag) and start.darf(benutzer, tour, tag)
            and any(h.station_id == station.pk for h in ablauf.halte(tour, tag)))  # fmt: skip


def melden(station: Station, von, bis, bezeichnung: str, benutzer) -> StationsSchliesszeit:
    """Die Mannschaft trägt ein, was sie an der Station erfahren hat. Es gilt gleich – mit dem
    Vorschlag je Tour (``vorschlag()``) –, aber erst ab morgen: wer heute unterwegs ist, fährt
    zu Ende. Die Fahrdienstleitung bekommt Bescheid und kann alles ändern."""
    heute = timezone.localdate()
    if station.ausgabestelle_id:
        raise SchliessFehler("Schließzeiten der Ausgabestellen trägt die Verwaltung ein.")
    if not von or not bis:
        raise SchliessFehler("Bitte beide Tage eintragen.")
    if bis < von:
        raise SchliessFehler("Das Ende liegt vor dem Beginn.")
    if bis < heute:
        raise SchliessFehler("Diese Zeit ist schon vorbei.")
    if (bis - von).days >= HOECHSTENS_TAGE:
        raise SchliessFehler("Bitte höchstens ein Jahr eintragen.")
    if StationsSchliesszeit.objects.filter(station=station, von__lte=bis, bis__gte=von).exists():
        raise SchliessFehler("Für diese Zeit ist bei dieser Station schon eine Schließzeit "
                             "eingetragen.")  # fmt: skip
    name = benutzer.get_full_name() or benutzer.get_username()
    zeit = StationsSchliesszeit.objects.create(
        station=station,
        von=von,
        bis=bis,
        bezeichnung=(bezeichnung or "").strip()[:100],
        eingetragen_von=name,
        gemeldet_am=heute,
    )
    speichern(zeit, {z["tour"].pk: z["wahl"] for z in betroffene(zeit)}, name)
    _leitung_melden(zeit)
    return zeit


def _leitung_melden(zeit: StationsSchliesszeit) -> None:
    from django.conf import settings

    from apps.core import benachrichtigung

    link = reverse("touren:schliesszeit", args=[zeit.pk])
    if settings.DOMAIN:  # ohne Domain (Entwicklung) bleibt nur der Pfad
        link = f"https://{settings.DOMAIN}{link}"
    zeilen = []
    for st in zeit.touren.select_related("tour"):
        zeilen.append(f"- {st.tour}: {st.get_art_display()}")
    text = (f"Guten Tag,\n\n{zeit.eingetragen_von} hat unterwegs gemeldet: {zeit.station} ist vom "
            f"{zeit.von:%d.%m.%Y} bis {zeit.bis:%d.%m.%Y} geschlossen"
            + (f" ({zeit.bezeichnung})" if zeit.bezeichnung else "")
            + ".\n\nFür die Touren ist vorerst eingetragen:\n"
            + ("\n".join(zeilen) if zeilen else "- keine Tour hält dort in dieser Zeit")
            + f"\n\nPrüfen und ändern: {link}\n")  # fmt: skip
    benachrichtigung.melden(ART, benachrichtigung.empfaenger(ART),
                            f"Schließzeit gemeldet: {zeit.station}", text,
                            schluessel=zeit.pk)  # fmt: skip


# --- Übersicht ----------------------------------------------------------------------------------


def uebersicht(heute: dt.date | None = None, alle: bool = False) -> dict:
    """Die Schließzeiten für die Liste: Ausgabestellen und andere Stationen getrennt, je nach
    Namen geordnet, mit den Touren, die in der Zeit dort halten."""
    from apps.ausgabe.models import Schliesszeit

    heute = heute or timezone.localdate()
    stellen = Schliesszeit.objects.select_related("ausgabestelle")
    stationen = StationsSchliesszeit.objects.select_related("station")
    if not alle:
        stellen, stationen = stellen.filter(bis__gte=heute), stationen.filter(bis__gte=heute)

    def zeile(zeit, name, art=""):
        return {"zeit": zeit, "name": str(name), "art": art, "touren": betroffene(zeit),
                "laeuft": zeit.von <= heute <= zeit.bis,
                "in_tagen": max((zeit.von - heute).days, 0),
                # läuft sie: Tage bis zum ersten Tag danach (1 = morgen wieder geöffnet)
                "offen_in": (zeit.bis - heute).days + 1}  # fmt: skip

    return {
        "stellen": sorted((zeile(z, z.ausgabestelle) for z in stellen),
                          key=lambda z: (z["name"].lower(), z["zeit"].von)),
        "stationen": sorted((zeile(z, z.station, z.station.get_art_display()) for z in stationen),
                            key=lambda z: (z["name"].lower(), z["zeit"].von)),
    }  # fmt: skip


# --- Benachrichtigung ---------------------------------------------------------------------------


def _tage_text(liste: list[dt.date]) -> str:
    kurz = [f"{ablauf.kuerzel(d)} {d:%d.%m.}" for d in liste]
    if len(kurz) <= 3:
        return ", ".join(kurz)
    return f"{kurz[0]} bis {kurz[-1]} ({len(kurz)} Fahrtage)"


def _konten(tour: Tour, tage_: list[dt.date]) -> list:
    konten = []
    for tag in tage_:
        for b in ablauf.besetzung(tour, tag):
            konto = getattr(b["person"], "konto", None) if b["person"] else None
            if konto is not None and konto.is_active and konto not in konten:
                konten.append(konto)
    return konten


def _text(st: SchliessTour, tage_: list[dt.date], ganz: bool) -> str:
    if ganz:
        return f"{st.tour} fällt aus: {_tage_text(tage_)} – {grund(st.zeit)}."
    station = station_von(st.zeit)
    return (f"{st.tour}: Halt „{station}“ entfällt am {_tage_text(tage_)} – "
            f"{grund(st.zeit)}.")  # fmt: skip


def benachrichtigen(jetzt: dt.datetime | None = None) -> int:
    """Push an die Mannschaft für entfallende Halte und für ausfallende Touren, die nicht über den
    Fahrerplan laufen (die meldet der Fahrdienst). Bis zu 14 Tage vorher, dazu am Vortag."""
    from apps.core import push

    jetzt = timezone.localtime(jetzt)
    if not TAGSUEBER[0] <= jetzt.hour < TAGSUEBER[1]:
        return 0
    heute = jetzt.date()
    morgen = heute + dt.timedelta(days=1)
    grenze = heute + dt.timedelta(days=VORLAUF_TAGE)
    anzahl = 0
    offen = SchliessTour.objects.filter(tour__aktiv=True).filter(
        Q(schliesszeit__bis__gte=heute) | Q(stationszeit__bis__gte=heute))  # fmt: skip
    offen = offen.exclude(art=FAEHRT)
    offen = offen.select_related("tour__fahrdienst_tour", "schliesszeit__ausgabestelle",
                                 "stationszeit__station")  # fmt: skip
    for st in offen:
        kommend = [d for d in tage(st.zeit, st.tour) if d >= heute]
        # Fällt die Tour an einem Tag ganz aus? Sonst entfällt dort nur der Halt – auch bei
        # „Tour fällt aus“, solange sie noch einer anderen Stelle Ware bringt.
        aus = set(ausfalltage(st.tour, kommend))
        halt_tage = [d for d in kommend if d not in aus]
        ganz = not halt_tage
        if ganz and _ueber_fahrerplan(st.tour):
            continue  # das meldet der Fahrdienst
        kommend = kommend if ganz else halt_tage
        if not kommend or kommend[0] > grenze:
            continue
        link = f"{reverse('touren:heute')}?tag={kommend[0]:%Y-%m-%d}"
        if st.gemeldet_am is None:
            konten = _konten(st.tour, [d for d in kommend if d <= grenze][:5])
            titel = "Tour fällt aus" if ganz else "Halt entfällt"
            if konten:
                text = "Achtung: " + _text(st, kommend, ganz)
                anzahl += push.an_benutzer(konten, titel, text, link, f"schliessung-{st.pk}")
            st.gemeldet_am = jetzt
            st.erinnert_bis = morgen if kommend[0] <= morgen else None
            st.save(update_fields=["gemeldet_am", "erinnert_bis"])
        elif morgen in kommend and (st.erinnert_bis is None or st.erinnert_bis < morgen):
            konten = _konten(st.tour, [morgen])
            if konten:
                anzahl += push.an_benutzer(konten, "Morgen: " + (
                    "Tour fällt aus" if ganz else "Halt entfällt"),
                    _text(st, [morgen], ganz), link, f"schliessung-{st.pk}")  # fmt: skip
            st.erinnert_bis = morgen
            st.save(update_fields=["erinnert_bis"])
    return anzahl
