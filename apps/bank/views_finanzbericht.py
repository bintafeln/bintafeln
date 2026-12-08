"""Finanzbericht als Präsentation im Browser (ADR 0263)."""

from django.shortcuts import render
from django.views.decorators.cache import never_cache

from apps.bank import finanzbericht
from apps.konten import rollen


def _jahr(request) -> int:
    jahre = finanzbericht.jahre()
    try:
        jahr = int(request.GET.get("jahr", ""))
    except ValueError:
        jahr = finanzbericht.vorgabe_jahr()
    return jahr if 2000 <= jahr <= max(jahre) else finanzbericht.vorgabe_jahr()


@never_cache
@rollen.recht_erforderlich("bank.finanzbericht")
def praesentation(request):
    jahr = _jahr(request)
    return render(request, "bank/finanzbericht.html", {
        "bericht": finanzbericht.bericht(jahr),
        "jahre": finanzbericht.jahre(),
    })  # fmt: skip
