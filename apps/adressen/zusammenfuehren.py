"""Doppelte Adressen zusammenführen (ADR 0202).

Zwei oder mehr Adressen werden eine: Die Person wählt, welche bleibt und welcher Wert je Feld gilt;
alles, was an den anderen hängt (Spenden, Bestätigungen, Belege, Mitgliedschaft, Einsätze,
Lastschriften …), zieht um, die anderen Adressen gehen in den Papierkorb. Umgehängt wird über die
Verweise der Datenbank – ohne Wissen über einzelne Module. Was je Adresse nur einmal geht
(Mitgliedschaft, Benutzerkonto, Station, verschiedene Bankverbindungen), wird nicht geraten: Dann
gibt es ein Hindernis und es passiert nichts.

Doppelte Spenden (gleicher Betrag, höchstens ``SPENDEN_TAGE`` auseinander, an verschiedenen der
Adressen) werden vorgeschlagen; weg kommt nur, was die Person bestätigt, und nie eine Spende mit
Bestätigung oder mit etwas, das an ihr hängt (z. B. ein Kontoumsatz).
"""

from __future__ import annotations

from dataclasses import dataclass

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.utils import timezone

from apps.adressen.models import Adresse, Bankverbindung, iban_normal
from apps.core import papierkorb

HOECHSTENS = 6  # so viele Adressen auf einmal
SPENDEN_TAGE = 2
# Felder, bei denen die Person wählt, welcher Wert gilt (in der Reihenfolge der Vorschau)
FELDER = ("art", "organisation", "anrede", "titel", "vorname", "nachname", "anrede2", "vorname2",
          "nachname2", "geburtsdatum",
          "ansprechperson", "strasse", "zusatz", "plz", "ort", "land", "telefon", "mobil", "email",
          "webseite", "einwilligung_post", "einwilligung_email", "veroeffentlichen",
          "nicht_zustellbar_seit")  # fmt: skip
BANK_FELDER = ("iban", "zahlungsart", "mandat_art", "mandat_erteilt_am", "mandat_gueltig_bis",
               "mandatsreferenz", "abo", "abo_betrag", "abo_betrag_neu", "abo_betrag_ab",
               "abo_naechster_einzug", "abo_erste_zahlung", "abo_letzte_zahlung")  # fmt: skip


class Fehler(Exception):
    """Meldung für die Oberfläche; es wurde nichts geändert."""


def _verweise():
    """Alles, was auf eine Adresse zeigt (auch aus Modulen)."""
    return [r for r in Adresse._meta.related_objects if r.related_model is not Bankverbindung]


def _hat(rel, adressen) -> list[int]:
    """pks der Adressen, an denen über ``rel`` etwas hängt."""
    name = rel.field.name
    return list(
        rel.related_model._default_manager.filter(**{f"{name}__in": adressen})
        .values_list(f"{name}__pk", flat=True).distinct()
    )  # fmt: skip


def _banken(adressen) -> list[Bankverbindung]:
    return list(Bankverbindung.objects.filter(adresse__in=adressen))


def hindernisse(adressen: list[Adresse]) -> list[str]:
    """Warum sich diese Adressen nicht zusammenführen lassen (leer = es geht)."""
    gruende = []
    if not 2 <= len(adressen) <= HOECHSTENS:
        return [f"Bitte zwei bis {HOECHSTENS} Adressen anhaken."]
    if sum(1 for a in adressen if a.konto_id) > 1:
        gruende.append("Mehrere dieser Adressen haben ein Benutzerkonto.")
    for rel in _verweise():
        if rel.one_to_one and len(_hat(rel, adressen)) > 1:
            gruende.append(
                f"Mehrere dieser Adressen haben: {rel.related_model._meta.verbose_name}."
            )
    ibans = {iban_normal(b.iban) for b in _banken(adressen) if b.iban}
    if len(ibans) > 1:
        gruende.append("Die Adressen haben verschiedene Bankverbindungen (IBAN).")
    referenzen = {b.mandatsreferenz for b in _banken(adressen) if b.mandatsreferenz}
    if len(referenzen) > 1:
        gruende.append("Die Adressen haben verschiedene Mandatsreferenzen.")
    return gruende


def _gefuellt(a: Adresse) -> int:
    return sum(1 for f in FELDER if getattr(a, f) not in ("", None))


def vorschlag_bleibt(adressen: list[Adresse]) -> Adresse:
    """Welche Adresse am besten bleibt: die mit Benutzerkonto oder etwas Einmaligem, sonst die mit
    dem meisten, was an ihr hängt, dann die mit den meisten Angaben, dann die älteste."""
    einmalig = {pk for rel in _verweise() if rel.one_to_one for pk in _hat(rel, adressen)}
    menge = dict.fromkeys((a.pk for a in adressen), 0)
    for rel in _verweise():
        if rel.one_to_one or rel.many_to_many:
            continue
        name = rel.field.name
        for pk in rel.related_model._default_manager.filter(
            **{f"{name}__in": adressen}
        ).values_list(f"{name}__pk", flat=True):
            menge[pk] += 1
    return max(adressen, key=lambda a: (bool(a.konto_id), a.pk in einmalig, menge[a.pk],
                                        _gefuellt(a), -a.pk))  # fmt: skip


def _anzeige(a: Adresse, feld: str) -> str:
    wert = getattr(a, feld)
    if feld == "art":
        return a.get_art_display()
    if hasattr(wert, "strftime"):
        return f"{wert:%d.%m.%Y}"
    return str(wert or "")


def unterschiede(adressen: list[Adresse], bleibt: Adresse) -> list[dict]:
    """Felder mit mehr als einem verschiedenen (nicht leeren) Wert: je Feld die Werte zur Wahl,
    vorgewählt der der bleibenden Adresse, sonst der erste vorhandene."""
    zeilen = []
    for feld in FELDER:
        werte = [(a, getattr(a, feld)) for a in adressen if getattr(a, feld) not in ("", None)]
        if len({str(w).strip().lower() for _, w in werte}) < 2:
            continue
        vorwahl = bleibt.pk if getattr(bleibt, feld) not in ("", None) else werte[0][0].pk
        zeilen.append({
            "feld": feld, "titel": Adresse._meta.get_field(feld).verbose_name,
            "werte": [(a.pk, _anzeige(a, feld)) for a in adressen], "vorwahl": vorwahl,
        })  # fmt: skip
    return zeilen


def haengt_daran(adressen: list[Adresse]) -> list[tuple[str, int]]:
    """Was an den Adressen hängt und nach dem Zusammenführen an der einen steht."""
    liste = []
    for rel in _verweise():
        name = rel.field.name
        anzahl = rel.related_model._default_manager.filter(
            **{f"{name}__in": adressen}
        ).distinct().count()  # fmt: skip
        if anzahl:
            meta = rel.related_model._meta
            liste.append((str(meta.verbose_name_plural if anzahl > 1 else meta.verbose_name),
                          anzahl))  # fmt: skip
    if _banken(adressen):
        liste.append(("Bankverbindung", 1))
    return sorted(liste)


# --- Doppelte Spenden -----------------------------------------------------------------------


@dataclass
class Paar:
    bleibt: object
    weg: object


def _geschuetzt(spende) -> bool:
    """Bestätigt oder es hängt etwas daran (Kontoumsatz, Beleg …): nie entfernen."""
    if spende.bestaetigung_id:
        return True
    return any(
        rel.related_model._default_manager.filter(**{rel.field.name: spende}).exists()
        for rel in spende._meta.related_objects
    )


def doppelte_spenden(adressen: list[Adresse]) -> list[Paar]:
    """Geldspenden mit gleichem Betrag, höchstens ``SPENDEN_TAGE`` auseinander, an verschiedenen
    der Adressen. Je Paar bleibt die geschützte, sonst die mit Beleg, sonst die ältere; sind beide
    geschützt, ist es kein Paar."""
    from apps.spenden.models import Spende

    spenden = list(Spende.objects.filter(adresse__in=adressen, art=Spende.Art.GELD,
                                         betrag__isnull=False)
                   .select_related("adresse").order_by("datum", "pk"))  # fmt: skip
    vergeben: set[int] = set()
    paare = []
    for i, s in enumerate(spenden):
        if s.pk in vergeben:
            continue
        for t in spenden[i + 1 :]:
            if (t.datum - s.datum).days > SPENDEN_TAGE:
                break
            if t.pk in vergeben or t.betrag != s.betrag or t.adresse_id == s.adresse_id:
                continue
            schutz_s, schutz_t = _geschuetzt(s), _geschuetzt(t)
            if schutz_s and schutz_t:
                continue
            if schutz_t or (not schutz_s and t.belegnummer and not s.belegnummer):
                paare.append(Paar(bleibt=t, weg=s))
            else:
                paare.append(Paar(bleibt=s, weg=t))
            vergeben.update({s.pk, t.pk})
            break
    return paare


# --- Zusammenführen -------------------------------------------------------------------------


def _felder_setzen(bleibt: Adresse, weg: list[Adresse], wahl: dict[str, int]) -> None:
    alle = [bleibt, *weg]
    nach_pk = {a.pk: a for a in alle}
    mails = [m for a in alle for m in a.emails]  # vor dem Überschreiben der Haupt-E-Mail
    notizen = []
    for a in alle:
        if a.notiz.strip() and a.notiz.strip() not in notizen:
            notizen.append(a.notiz.strip())
    werte = {}
    for feld in FELDER:
        wert = getattr(nach_pk.get(wahl.get(feld), bleibt), feld)
        if wert in ("", None):  # leer oder nichts gewählt: der erste vorhandene Wert
            wert = next((getattr(a, feld) for a in alle if getattr(a, feld) not in ("", None)),
                        wert)  # fmt: skip
        werte[feld] = wert
    for feld, wert in werte.items():
        setattr(bleibt, feld, wert)
    bleibt.notiz = "\n\n".join(notizen)
    # alle übrigen E-Mail-Adressen bleiben als weitere erhalten (clean() ordnet sie)
    bleibt.email_weitere = ", ".join(mails)


def _bank_zusammen(bleibt: Adresse, weg: list[Adresse]) -> None:
    """Füllt die Bankverbindung der bleibenden Adresse aus denen der anderen (gleiche IBAN oder
    nur eine vorhanden – das prüft ``hindernisse()``)."""
    andere = list(Bankverbindung.objects.filter(adresse__in=weg))
    if not andere:
        return
    ziel = Bankverbindung.objects.filter(adresse=bleibt).first() or Bankverbindung(adresse=bleibt)
    for feld in BANK_FELDER:
        if getattr(ziel, feld) not in ("", None):
            continue
        quelle = next((b for b in andere if getattr(b, feld) not in ("", None)), None)
        if quelle is None:
            continue
        setattr(ziel, feld, getattr(quelle, feld))
        if feld == "mandatsreferenz":  # eindeutig: erst dort freigeben
            quelle.mandatsreferenz = ""
            quelle.save(update_fields=["mandatsreferenz"])
    ziel.save()


def _umhaengen(bleibt: Adresse, weg: list[Adresse]) -> None:
    for rel in _verweise():
        name, modell = rel.field.name, rel.related_model
        betroffen = modell._default_manager.filter(**{f"{name}__in": weg}).distinct()
        try:
            with transaction.atomic():
                for objekt in betroffen:
                    if rel.many_to_many:
                        feld = getattr(objekt, name)
                        feld.add(bleibt)
                        feld.remove(*weg)
                    else:
                        setattr(objekt, name, bleibt)
                        objekt.save(update_fields=[name])
        except IntegrityError:
            raise Fehler(
                f"„{modell._meta.verbose_name_plural}“ lassen sich nicht umhängen, weil derselbe "
                "Eintrag schon an der bleibenden Adresse steht. Bitte dort erst bereinigen."
            ) from None


def _serienbriefe(bleibt: Adresse, weg: list[Adresse]) -> None:
    """Im Verlauf der Serienbriefe stehen Empfänger als „a:<pk>“."""
    from apps.serienbriefe.models import Versand

    for a in weg:
        alt, neu = f"a:{a.pk}", f"a:{bleibt.pk}"
        for v in Versand.objects.filter(empfaenger__contains=[alt]):
            v.empfaenger = list(dict.fromkeys(neu if e == alt else e for e in v.empfaenger))
            v.save(update_fields=["empfaenger"])


def zusammenfuehren(benutzer, adressen: list[Adresse], bleibt_pk: int, wahl: dict[str, int],
                    spenden_weg: set[int]) -> Adresse:  # fmt: skip
    """Führt ``adressen`` zur Adresse ``bleibt_pk`` zusammen. ``wahl``: Feld → pk der Adresse,
    deren Wert gilt; ``spenden_weg``: pks doppelter Spenden, die in den Papierkorb sollen (nur aus
    ``doppelte_spenden()``). Alles oder nichts."""
    gruende = hindernisse(adressen)
    if gruende:
        raise Fehler(" ".join(gruende))
    bleibt = next((a for a in adressen if a.pk == bleibt_pk), None)
    if bleibt is None:
        raise Fehler("Bitte wählen, welche Adresse bleibt.")
    weg = [a for a in adressen if a.pk != bleibt.pk]
    wer = benutzer.get_full_name() or benutzer.get_username()
    try:
        with transaction.atomic():
            erlaubt = {p.weg.pk: p.weg for p in doppelte_spenden(adressen)}
            ueberzaehlig = [erlaubt[pk] for pk in spenden_weg if pk in erlaubt]
            if ueberzaehlig:
                papierkorb.loeschen(
                    benutzer, "Spende",
                    f"{len(ueberzaehlig)} doppelte Spenden von {bleibt.name} (zusammengeführt)",
                    *ueberzaehlig, recht="spenden.erfassen",
                )  # fmt: skip
            kategorien = {k for a in adressen for k in a.kategorien.all()}
            _felder_setzen(bleibt, weg, wahl)
            konto = next((a for a in weg if a.konto_id), None)
            if konto is not None:
                benutzerkonto = konto.konto
                konto.konto = None
                konto.save(update_fields=["konto"])
                bleibt.konto = benutzerkonto
            bleibt.geaendert_am, bleibt.geaendert_von = timezone.now(), wer[:150]
            try:
                bleibt.clean()
            except ValidationError as fehler:
                raise Fehler(" ".join(fehler.messages)) from None
            bleibt.save()
            bleibt.kategorien.add(*kategorien)
            _bank_zusammen(bleibt, weg)
            _umhaengen(bleibt, weg)
            _serienbriefe(bleibt, weg)
            papierkorb.loeschen(
                benutzer, "Adresse",
                f"{len(weg)} Adresse{'n' if len(weg) > 1 else ''}, zusammengeführt mit "
                f"{bleibt.name} (Nr. {bleibt.nummer})",
                *weg, recht="adressen.loeschen",
            )  # fmt: skip
    except ProtectedError:
        raise Fehler(
            "An einer der Adressen hängt noch etwas, das sich nicht umhängen ließ."
        ) from None
    return bleibt
