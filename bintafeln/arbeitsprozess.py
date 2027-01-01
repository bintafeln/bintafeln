"""Lebenszeichen eines Arbeitsprozesses von gunicorn (gesetzt in ``gunicorn.conf.py``).

gunicorn beendet einen Prozess, der länger als ``BINTAFELN_TIMEOUT`` an einer Anfrage sitzt. Beim
Herunterladen großer Dateien ist das kein Hängenbleiben: Wer sie Stück für Stück ausliefert, ruft
nach jedem Stück ``lebenszeichen()`` auf. Außerhalb von gunicorn geschieht dabei nichts.
"""

_melden = None


def setzen(melden) -> None:
    global _melden  # noqa: PLW0603 – einmal je Prozess beim Start
    _melden = melden


def lebenszeichen() -> None:
    if _melden:
        _melden()
