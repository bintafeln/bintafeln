"""Touren bei einer Schließzeit der Ausgabestelle (ADR 0234).

Hält eine Tour an einer Ausgabestelle, die geschlossen hat, legt die Tafel bei der Schließzeit je
Tour fest, was passiert: die ganze Tour fällt aus oder nur der Halt an der Ausgabestelle entfällt.
Ohne Wahl fährt die Tour wie immer.

- Fällt eine Tour aus dem Fahrerplan ganz aus, steht sie dort an jedem betroffenen Tag als
  gestrichen (``apps.fahrdienst.streichung``, mit Verweis auf die Schließzeit); der Fahrdienst
  benachrichtigt die Mannschaft. Ändert sich die Schließzeit, gleicht ``abgleichen()`` ab.
- Eigene Touren (ohne Fahrerplan) und entfallende Halte meldet dieses Modul selbst
  (``benachrichtigen()``): bis zu 14 Tage vorher und am Vortag, per Push.
"""

import datetime as dt

from django.urls import reverse
from django.utils import timezone

from apps.touren import ablauf
from apps.touren.models import SchliessTour, Station, Tour

GANZ, HALT, FAEHRT = SchliessTour.Art.GANZ, SchliessTour.Art.HALT, SchliessTour.Art.FAEHRT
VORLAUF_TAGE = 14
TAGSUEBER = (8, 20)
HOECHSTENS_TAGE = 400  # eine Schließzeit über mehr als ein Jahr betrachtet niemand je Tag


def station_von(schliesszeit) -> Station | None:
    """Die Station der geschlossenen Ausgabestelle (jede Ausgabestelle ist eine, ADR 0171)."""
    return Station.objects.filter(ausgabestelle_id=schliesszeit.ausgabestelle_id).first()


def grund(schliesszeit) -> str:
    zusatz = f" ({schliesszeit.bezeichnung})" if schliesszeit.bezeichnung else ""
    return f"{schliesszeit.ausgabestelle} geschlossen{zusatz}"


def _ueber_fahrerplan(tour: Tour) -> bool:
    return bool(tour.fahrdienst_tour_id and not tour.datum and ablauf._fahrdienst_an())


def tage(schliesszeit, tour: Tour, station: Station | None = None) -> list[dt.date]:
    """Die Tage der Schließzeit, an denen die Tour fährt und dabei an der Ausgabestelle hält."""
    station = station or station_von(schliesszeit)
    if station is None:
        return []
    halte = [h for h in tour.halte.all() if h.station_id == station.pk]
    if not halte:
        return []
    ergebnis = []
    anzahl = min((schliesszeit.bis - schliesszeit.von).days + 1, HOECHSTENS_TAGE)
    for i in range(max(anzahl, 0)):
        tag = schliesszeit.von + dt.timedelta(days=i)
        kurz = ablauf.kuerzel(tag)
        if ablauf.faehrt_am(tour, tag) and any(
            not ablauf.wochentage(h.wochentage) or kurz in ablauf.wochentage(h.wochentage)
            for h in halte
        ):
            ergebnis.append(tag)
    return ergebnis


def betroffene(schliesszeit) -> list[dict]:
    """Die Touren, die in der Schließzeit an der Ausgabestelle halten: je Tour die Tage, die
    gespeicherte Wahl (oder None) und was ausgewählt angezeigt wird – vorgeschlagen ist „fällt
    aus“."""
    station = station_von(schliesszeit)
    if station is None:
        return []
    gespeichert = {st.tour_id: st for st in schliesszeit.touren.all()}
    zeilen = []
    touren = (Tour.objects.filter(aktiv=True, halte__station=station).distinct()
              .select_related("fahrdienst_tour").prefetch_related("halte"))  # fmt: skip
    for tour in touren:
        liste = tage(schliesszeit, tour, station)
        if not liste:
            continue
        st = gespeichert.get(tour.pk)
        zeilen.append({"tour": tour, "tage": liste, "gespeichert": st,
                       "wahl": st.art if st else GANZ,
                       "fahrerplan": _ueber_fahrerplan(tour)})  # fmt: skip
    return sorted(zeilen, key=lambda z: z["tour"].name.lower())


def speichern(schliesszeit, wahl: dict, von: str = "") -> int:
    """Die Wahl je Tour übernehmen (``{tour_pk: "ganz" | "halt" | "faehrt"}``) und den Fahrerplan
    abgleichen. Ergebnis: Zahl der Touren, die ausfallen oder einen Halt verlieren."""
    for z in betroffene(schliesszeit):
        tour, st = z["tour"], z["gespeichert"]
        art = wahl.get(tour.pk, FAEHRT)
        if art not in (GANZ, HALT, FAEHRT):
            art = FAEHRT
        if st is None:
            SchliessTour.objects.create(schliesszeit=schliesszeit, tour=tour, art=art)
        elif st.art != art:
            # neu gewählt: die Mannschaft erfährt es neu
            st.art, st.gemeldet_am, st.erinnert_bis = art, None, None
            st.save()
    abgleichen(schliesszeit, von)
    return schliesszeit.touren.exclude(art=FAEHRT).count()


def abgleichen(schliesszeit, von: str = "") -> None:
    """Fallen Touren aus dem Fahrerplan ganz aus, stehen sie dort an jedem betroffenen Tag als
    gestrichen – nicht mehr betroffene Tage werden wieder frei (z. B. kürzere Schließzeit)."""
    if not ablauf._fahrdienst_an():
        return
    from apps.fahrdienst import streichung
    from apps.fahrdienst.models import Streichung

    soll = set()
    station = station_von(schliesszeit)
    for st in schliesszeit.touren.filter(art=GANZ).select_related("tour__fahrdienst_tour"):
        tour = st.tour
        if not _ueber_fahrerplan(tour):
            continue
        for tag in tage(schliesszeit, tour, station):
            soll.add((tour.fahrdienst_tour_id, tag))
            streichung.streichen(tour.fahrdienst_tour, tag, grund(schliesszeit),
                                 von or "Schließzeit", schliesszeit=schliesszeit)  # fmt: skip
    for s in Streichung.objects.filter(schliesszeit=schliesszeit).select_related("tour"):
        if (s.tour_id, s.datum) not in soll:
            streichung.aufheben(s)
            s.delete()


def nach_speichern(sender, instance, created=False, raw=False, **kwargs) -> None:
    """Signal: eine geänderte Schließzeit (andere Tage) gleicht den Fahrerplan neu ab."""
    if raw or created:
        return
    if instance.touren.exists():
        abgleichen(instance)


def gestrichen(tour: Tour, datum: dt.date) -> str:
    """Fährt die Tour an dem Tag nicht? Dann der Grund, sonst "". Bei einer Tour aus dem
    Fahrerplan entscheidet die Streichung dort (auch von Hand gestrichen)."""
    if _ueber_fahrerplan(tour):
        from apps.fahrdienst.models import Streichung

        s = Streichung.objects.filter(tour_id=tour.fahrdienst_tour_id, datum=datum).first()
        return (s.grund or "Tour gestrichen") if s else ""
    st = (SchliessTour.objects.filter(tour=tour, art=GANZ, schliesszeit__von__lte=datum,
                                      schliesszeit__bis__gte=datum)
          .select_related("schliesszeit__ausgabestelle").first())  # fmt: skip
    return grund(st.schliesszeit) if st and datum in tage(st.schliesszeit, tour) else ""


def entfallend(tour: Tour, datum: dt.date) -> dict[int, str]:
    """Halte, die an dem Tag entfallen: {Station: Grund}."""
    ergebnis = {}
    for st in (SchliessTour.objects.filter(tour=tour, art=HALT, schliesszeit__von__lte=datum,
                                           schliesszeit__bis__gte=datum)
               .select_related("schliesszeit__ausgabestelle")):  # fmt: skip
        station = station_von(st.schliesszeit)
        if station is not None:
            ergebnis[station.pk] = grund(st.schliesszeit)
    return ergebnis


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


def _text(st: SchliessTour, tage_: list[dt.date]) -> str:
    if st.art == GANZ:
        return f"{st.tour} fällt aus: {_tage_text(tage_)} – {grund(st.schliesszeit)}."
    station = station_von(st.schliesszeit)
    return (f"{st.tour}: Halt „{station}“ entfällt am {_tage_text(tage_)} – "
            f"{grund(st.schliesszeit)}.")  # fmt: skip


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
    offen = SchliessTour.objects.filter(schliesszeit__bis__gte=heute, tour__aktiv=True)
    offen = offen.exclude(art=FAEHRT)
    offen = offen.select_related("tour__fahrdienst_tour", "schliesszeit__ausgabestelle")
    for st in offen:
        if st.art == GANZ and _ueber_fahrerplan(st.tour):
            continue
        kommend = [d for d in tage(st.schliesszeit, st.tour) if d >= heute]
        if not kommend or kommend[0] > grenze:
            continue
        link = f"{reverse('touren:heute')}?tag={kommend[0]:%Y-%m-%d}"
        if st.gemeldet_am is None:
            konten = _konten(st.tour, [d for d in kommend if d <= grenze][:5])
            titel = "Tour fällt aus" if st.art == GANZ else "Halt entfällt"
            if konten:
                anzahl += push.an_benutzer(konten, titel, "Achtung: " + _text(st, kommend), link,
                                           f"schliessung-{st.pk}")  # fmt: skip
            st.gemeldet_am = jetzt
            st.erinnert_bis = morgen if kommend[0] <= morgen else None
            st.save(update_fields=["gemeldet_am", "erinnert_bis"])
        elif morgen in kommend and (st.erinnert_bis is None or st.erinnert_bis < morgen):
            konten = _konten(st.tour, [morgen])
            if konten:
                anzahl += push.an_benutzer(konten, "Morgen: " + (
                    "Tour fällt aus" if st.art == GANZ else "Halt entfällt"),
                    _text(st, [morgen]), link, f"schliessung-{st.pk}")  # fmt: skip
            st.erinnert_bis = morgen
            st.save(update_fields=["erinnert_bis"])
    return anzahl
