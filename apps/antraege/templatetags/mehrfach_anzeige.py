"""Anmerkungen „hatte sich zusätzlich angemeldet“ in Listen rot hinterlegen."""

from django import template

from apps.antraege import mehrfach

register = template.Library()


@register.filter
def mehrfach_stufe(anmerkungen):
    """Stufe 0–3 für alle Anmerkungen eines Antrags (bereits geladene Liste)."""
    return mehrfach.stufe(anmerkungen)


@register.filter
def mehrfach_klasse(anmerkung, stufe):
    """CSS-Klasse für diese eine Anmerkung – leer, wenn sie keine Mehrfach-Anmeldung meldet."""
    return f"mehrfach-{stufe}" if stufe and mehrfach.ist(anmerkung) else ""
