"""Mehrfach angemeldet: Wer sich öfter anmeldet, bekommt beim Zusammenführen doppelter Anträge
je weiterem Antrag eine Anmerkung. Daran erkennen die Listen, wie oft das schon vorkam – und
färben diese Anmerkungen von dezent bis kräftig rot."""

KENNZEICHEN = "zusätzlich mit Antrag"


def text(datum: str, nummer: str) -> str:
    return f"Hatte sich am {datum} {KENNZEICHEN} {nummer} angemeldet."


def ist(anmerkung) -> bool:
    return KENNZEICHEN in (anmerkung.text or "")


def stufe(anmerkungen) -> int:
    """0 = nie, 1 = einmal, 2 = zweimal, 3 = dreimal und öfter zusätzlich angemeldet."""
    return min(3, sum(1 for m in anmerkungen if ist(m)))
