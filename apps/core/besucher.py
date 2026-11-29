"""Die Adresse (IP) eines Besuchers – für Drosseln und das Anmeldeprotokoll.

Der mitgelieferte Proxy (Caddy) schreibt die Adresse, die er selbst ermittelt hat, in ``X-Real-IP``
und überschreibt dabei, was der Besucher mitschickt. ``X-Forwarded-For`` kann hinter einem fremden
Proxy vom Besucher mitbestimmt sein und zählt deshalb nur, wenn ``X-Real-IP`` fehlt.
"""


def ip(request) -> str:
    echt = request.META.get("HTTP_X_REAL_IP", "").strip()
    if echt:
        return echt[:45]
    weitergeleitet = request.META.get("HTTP_X_FORWARDED_FOR", "")
    return (weitergeleitet.split(",")[0].strip() or request.META.get("REMOTE_ADDR", ""))[:45]
