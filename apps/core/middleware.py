from django.contrib.auth import get_user_model
from django.shortcuts import redirect

FREIE_PFADE = ("/einrichtung/", "/static/", "/media/", "/healthz/", "/app/")


def admin_existiert() -> bool:
    """Ist die Ersteinrichtung erledigt? Sie steht nur offen, solange es noch gar kein Konto gibt
    – nie wieder, nur weil das zuerst angelegte Konto später gesperrt oder gelöscht wurde."""
    return get_user_model().objects.exists()


class EinrichtungMiddleware:
    """Leitet auf die Einrichtungsseite um, solange es noch kein Konto gibt."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.path.startswith(FREIE_PFADE) and not admin_existiert():
            return redirect("core:einrichtung")
        return self.get_response(request)


# Zusätzliche Kopfzeilen für alle Seiten des Programms.
#
# - Seiten für Angemeldete merkt sich der Browser nicht: An gemeinsam genutzten Geräten (Tablet der
#   Ausgabestelle) blieben sie sonst nach dem Abmelden über „Zurück“ lesbar.
# - Content-Security-Policy: Durchgesetzt wird nur, was nichts stören kann (kein fremdes <base>,
#   keine eingebetteten Programme). Die strengere Regel läuft im Meldemodus („Report-Only“): Der
#   Browser blockiert nichts, zeigt Verstöße aber in seiner Konsole – so lässt sich prüfen, was
#   vor dem Scharfschalten noch anzupassen wäre.
CSP = "base-uri 'self'; object-src 'none'"
CSP_MELDEN = (
    "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
    "script-src 'self'; frame-src 'self' https://www.google.com; font-src 'self' data:; "
    "connect-src 'self'; worker-src 'self'; base-uri 'self'; object-src 'none'; "
    "form-action 'self'"
)


class KopfzeilenMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        antwort = self.get_response(request)
        html = antwort.get("Content-Type", "").startswith("text/html")
        if not html:
            return antwort
        angemeldet = getattr(getattr(request, "user", None), "is_authenticated", False)
        if angemeldet and not antwort.has_header("Cache-Control"):
            antwort["Cache-Control"] = "no-store"
        if not antwort.has_header("Content-Security-Policy"):
            antwort["Content-Security-Policy"] = CSP
            antwort["Content-Security-Policy-Report-Only"] = CSP_MELDEN
        return antwort
