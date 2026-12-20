"""Überraschung an Festtagen auf der ersten Seite nach der Anmeldung (ADR 0079, Nachtrag).

Ein eigener Baustein statt des Kontext-Prozessors: Gemerkt wird erst, wenn die ganze Seite
wirklich gezeichnet wird – nicht bei Antworten ohne Seite (PDF, Weiterleitung, Teilstück).
"""

from django import template

from apps.core import anlaesse

register = template.Library()


@register.inclusion_tag("includes/anlass_einmal.html", takes_context=True)
def anlass_einmal(context) -> dict:
    request = context.get("request")
    return anlaesse.nach_anmeldung(request) if request else {}
