"""Post der Verwaltung an die Ausgabestellen (ADR 0142).

Die Verwaltung schreibt an eine, mehrere oder alle Ausgabestellen. Bei der Ausgabestelle fliegt
eine Eule mit einem Brief in die Kopfzeile und bleibt dort sitzen, bis die Post gelesen ist
(``static/js/eulenpost.js``); die Kopfzeile fragt jede Minute nach. „Wichtige“ Post legt
zusätzlich einen Hinweis über die Seite. Gelesen ist Post je Ausgabestelle, sobald dort jemand
„Gelesen“ bestätigt; die Verwaltung sieht, wer wann gelesen hat. Die Ausgabestelle kann auf
jede Post antworten (``antworten()``, ADR 0216): Die Antwort ist eine ``StellenNachricht`` mit
Bezug zur Post und steht bei der Verwaltung unter „Post an uns“ und unter der Post auf
„Post von uns“ (ADR 0226).
"""

from dataclasses import dataclass

from django.db import transaction
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils import timezone

from apps.kunden.models import Ausgabestelle, PostEmpfang, Rundschreiben


def _name(benutzer) -> str:
    return (benutzer.get_full_name() or benutzer.get_username())[:150]


@transaction.atomic
def schreiben(stellen, benutzer, betreff: str, text: str, wichtig: bool = False) -> Rundschreiben:
    r = Rundschreiben.objects.create(betreff=betreff.strip()[:200], text=text.strip()[:4000],
                                     wichtig=wichtig, von=_name(benutzer),
                                     benutzer=benutzer)  # fmt: skip
    PostEmpfang.objects.bulk_create([PostEmpfang(rundschreiben=r, stelle=s) for s in stellen])
    return r


def ungelesen(stelle):
    """Ungelesene Post an diese Ausgabestelle, älteste zuerst."""
    if stelle is None:
        return PostEmpfang.objects.none()
    return (PostEmpfang.objects.filter(stelle=stelle, gelesen_am__isnull=True)
            .select_related("rundschreiben").order_by("rundschreiben__erstellt_am"))  # fmt: skip


def stand(stelle) -> dict:
    """Was die Kopfzeile braucht: Zahl der ungelesenen und die älteste wichtige (für den
    Hinweis über der Seite)."""
    offen = list(ungelesen(stelle))
    wichtig = next((e for e in offen if e.rundschreiben.wichtig), None)
    return {"zahl": len(offen), "wichtig": wichtig,
            "schluessel": ",".join(str(e.pk) for e in offen)}  # fmt: skip


@dataclass
class Filter:
    """Filter und Sortierung der Post (ADR 0226): ``stand`` ungelesen/gelesen/antwort/offen,
    ``stelle`` nur für die Verwaltung."""

    q: str = ""
    stand: str = ""
    stelle: str = ""
    wichtig: bool = False
    sort: str = "neu"

    @classmethod
    def aus(cls, daten) -> "Filter":
        f = cls(q=daten.get("q", "").strip()[:100], stand=daten.get("stand", ""),
                stelle=daten.get("stelle", ""), wichtig=daten.get("wichtig") == "1",
                sort=daten.get("sort", "neu"))  # fmt: skip
        if f.stand not in dict(STAENDE):
            f.stand = ""
        if f.sort not in dict(SORTIERUNGEN):
            f.sort = "neu"
        if not f.stelle.isdigit():
            f.stelle = ""
        return f

    @property
    def aktiv(self) -> bool:
        return bool(self.q or self.stand or self.stelle or self.wichtig)


STAENDE = [("", "alle"), ("ungelesen", "noch nicht gelesen"), ("gelesen", "gelesen"),
           ("antwort", "mit Antwort"), ("offen", "Antwort noch offen")]  # fmt: skip
SORTIERUNGEN = [("neu", "neueste zuerst"), ("alt", "älteste zuerst"), ("betreff", "Betreff A–Z")]
_FOLGE = {"neu": ["-erstellt_am", "-pk"], "alt": ["erstellt_am", "pk"],
          "betreff": [Lower("betreff"), "-erstellt_am"]}  # fmt: skip


def _suche(q: str, vorn: str = "") -> Q:
    return (Q(**{f"{vorn}betreff__icontains": q}) | Q(**{f"{vorn}text__icontains": q})
            | Q(**{f"{vorn}von__icontains": q})
            | Q(**{f"{vorn}antworten__text__icontains": q}))  # fmt: skip


def postfach(stelle, f: Filter | None = None, anzahl: int = 100) -> list:
    """Die Post an diese Ausgabestelle, gefiltert und sortiert; ``e.antworten`` sind ihre
    eigenen Antworten darauf (nie die anderer Ausgabestellen)."""
    if stelle is None:
        return []
    f = f or Filter()
    qs = PostEmpfang.objects.filter(stelle=stelle)
    if f.q:
        qs = qs.filter(_suche(f.q, "rundschreiben__"))
    if f.wichtig:
        qs = qs.filter(rundschreiben__wichtig=True)
    if f.stand == "ungelesen":
        qs = qs.filter(gelesen_am__isnull=True)
    elif f.stand == "gelesen":
        qs = qs.filter(gelesen_am__isnull=False)
    elif f.stand in ("antwort", "offen"):
        bedingung = {"rundschreiben__antworten__stelle": stelle}
        if f.stand == "offen":
            bedingung["rundschreiben__antworten__erledigt_am__isnull"] = True
        qs = qs.filter(**bedingung)
    folge = [x if not isinstance(x, str) else ("-" if x[0] == "-" else "")
             + "rundschreiben__" + x.lstrip("-") for x in _FOLGE[f.sort]]  # fmt: skip
    if f.sort == "betreff":
        folge[0] = Lower("rundschreiben__betreff")
    post = list(PostEmpfang.objects.filter(pk__in=qs.values("pk"))
                .select_related("rundschreiben").prefetch_related("rundschreiben__antworten")
                .order_by(*folge)[:anzahl])  # fmt: skip
    for e in post:
        eigene = [n for n in e.rundschreiben.antworten.all() if n.stelle_id == stelle.pk]
        e.antworten = sorted(eigene, key=lambda n: n.erstellt_am)
    return post


def gelesen(empfang: PostEmpfang, benutzer) -> None:
    if empfang.gelesen_am is None:
        empfang.gelesen_am, empfang.gelesen_von = timezone.now(), _name(benutzer)
        empfang.save(update_fields=["gelesen_am", "gelesen_von"])


def antworten(empfang: PostEmpfang, benutzer, text: str, basis: str = ""):
    """Antwort der Ausgabestelle auf eine Post: als Nachricht an die Verwaltung (mit Mail wie
    jede andere), verbunden mit der Post. Wer antwortet, hat gelesen."""
    from apps.kunden import an_verwaltung

    r = empfang.rundschreiben
    n = an_verwaltung.schreiben(empfang.stelle, benutzer, f"Antwort: {r.betreff}", text,
                                basis=basis, rundschreiben=r)  # fmt: skip
    gelesen(empfang, benutzer)
    return n


def gesendet(f: Filter | None = None, anzahl: int = 100, stelle=None) -> list:
    """Die geschriebene Post mit Lesestand je Ausgabestelle und den Antworten der
    Ausgabestellen (für die Verwaltung), gefiltert und sortiert. Mit ``stelle`` (oben im Menü
    gewählt) bekommt jede Post an sie ``r.eigener`` – den Empfang dort, zum Lesen und Antworten
    wie im Postfach der Ausgabestelle."""
    f = f or Filter()
    qs = Rundschreiben.objects.all()
    if f.q:
        qs = qs.filter(_suche(f.q))
    if f.wichtig:
        qs = qs.filter(wichtig=True)
    nur = {"empfaenge__stelle_id": int(f.stelle)} if f.stelle else {}
    if f.stelle:
        qs = qs.filter(**nur)
    if f.stand == "ungelesen":
        qs = qs.filter(**nur, empfaenge__gelesen_am__isnull=True)
    elif f.stand == "gelesen":
        offen = PostEmpfang.objects.filter(gelesen_am__isnull=True)
        if f.stelle:
            offen = offen.filter(stelle_id=int(f.stelle))
        qs = qs.exclude(pk__in=offen.values("rundschreiben_id"))
    elif f.stand in ("antwort", "offen"):
        bedingung = {"antworten__isnull": False}
        if f.stelle:
            bedingung = {"antworten__stelle_id": int(f.stelle)}
        if f.stand == "offen":
            bedingung["antworten__erledigt_am__isnull"] = True
        qs = qs.filter(**bedingung)
    post = list(Rundschreiben.objects.filter(pk__in=qs.values("pk"))
                .prefetch_related("empfaenge__stelle", "antworten__stelle")
                .order_by(*_FOLGE[f.sort])[:anzahl])  # fmt: skip
    for r in post:
        r.eigener = None
        if stelle is not None:
            r.eigener = next((e for e in r.empfaenge.all() if e.stelle_id == stelle.pk), None)
        if r.eigener:
            r.eigener.antworten = sorted((n for n in r.antworten.all()
                                          if n.stelle_id == stelle.pk),
                                         key=lambda n: n.erstellt_am)  # fmt: skip
    return post


def loeschen(rundschreiben: Rundschreiben, benutzer):
    """Die Post ganz löschen – bei allen Ausgabestellen, gelesen oder nicht – in den Papierkorb
    (wiederherstellbar mit dem Recht „kunden.nachrichten“)."""
    from apps.core import papierkorb

    return papierkorb.loeschen(benutzer, "Post an Ausgabestellen", rundschreiben.betreff,
                               rundschreiben, recht="kunden.nachrichten")  # fmt: skip


def waehlbare_stellen():
    return Ausgabestelle.objects.filter(aktiv=True).order_by("name")
