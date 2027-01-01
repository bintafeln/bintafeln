"""Schlüsselpaar für die verschlüsselten Sicherungen im Browser erzeugen (ADR 0297).

Dasselbe Format wie ``age-keygen`` (X25519, bech32, https://age-encryption.org/v1). Der private
Schlüssel wird nie gespeichert: Er steht nur in der einen Antwort, in der er angezeigt wird. In der
Sitzung bleiben bis zur Bestätigung der öffentliche Schlüssel und die letzten Zeichen des privaten,
damit bintafeln prüfen kann, ob er wirklich aufbewahrt wurde.
"""

from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

from apps.core import pdf

SITZUNG = "sicherungsschluessel"
ENDE = 4  # so viele letzte Zeichen werden abgefragt
_ZEICHEN = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"


def _pruefsumme(werte: list[int]) -> int:
    summe = 1
    for wert in werte:
        oben = summe >> 25
        summe = (summe & 0x1FFFFFF) << 5 ^ wert
        for i, g in enumerate((0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3)):
            summe ^= g if (oben >> i) & 1 else 0
    return summe


def bech32(vorsatz: str, daten: bytes) -> str:
    """``daten`` in der Schreibweise bech32 (BIP 173), wie age sie für Schlüssel verwendet."""
    bits = "".join(f"{b:08b}" for b in daten)
    bits += "0" * (-len(bits) % 5)
    werte = [int(bits[i : i + 5], 2) for i in range(0, len(bits), 5)]
    kopf = [ord(z) >> 5 for z in vorsatz] + [0] + [ord(z) & 31 for z in vorsatz]
    summe = _pruefsumme([*kopf, *werte, *[0] * 6]) ^ 1
    werte += [(summe >> 5 * (5 - i)) & 31 for i in range(6)]
    return vorsatz + "1" + "".join(_ZEICHEN[w] for w in werte)


def paar(schluessel: X25519PrivateKey) -> tuple[str, str]:
    """(privat, öffentlich) in der Schreibweise von age."""
    privat = bech32("age-secret-key-", schluessel.private_bytes_raw()).upper()
    return privat, bech32("age", schluessel.public_key().public_bytes_raw())


def erzeugen() -> tuple[str, str]:
    return paar(X25519PrivateKey.generate())


def blatt(privat: str) -> bytes:
    """Das Schlüsselblatt zum Ausdrucken."""
    doc = pdf.Pdf("Sicherungsschlüssel", "Gut aufbewahren – getrennt vom Server")
    doc.absatz(
        "Mit diesem Schlüssel lassen sich die Sicherungen von bintafeln öffnen. bintafeln hat ihn "
        "nicht gespeichert und kann ihn nicht noch einmal anzeigen. Geht er verloren, sind alle "
        "damit erstellten Sicherungen wertlos."
    )
    doc.ueberschrift("Der private Schlüssel (eine Zeile)")
    doc.absatz(privat)
    doc.ueberschrift("Aufbewahren")
    doc.absatz(
        "Am besten an zwei Orten, zum Beispiel ausgedruckt im Tresor und im Passwortmanager. Nicht "
        "auf dem Server und nicht zusammen mit den Sicherungen: Wer beides hat, kann alle Daten "
        "lesen."
    )
    doc.ueberschrift("Im Notfall")
    doc.absatz(
        "Den Schlüssel in eine Textdatei schreiben, zum Beispiel schluessel.txt, und die Sicherung "
        "auf dem Server zurückspielen. Die Schritte stehen in der Betriebsanleitung unter „Sichern "
        "und Wiederherstellen“."
    )
    return doc.erzeugen()
