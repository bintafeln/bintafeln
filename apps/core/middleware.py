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
