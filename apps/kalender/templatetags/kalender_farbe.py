"""Farbe einer Quelle im Kalender (ADR 0256): feste Farben als Klasse ``kal-farbe-…``, selbst
gewählte als CSS-Variable ``--kal`` im ``style``-Attribut."""

from django import template
from django.utils.html import format_html

from apps.kalender import termine

register = template.Library()


@register.filter
def kal_klasse(farbe: str) -> str:
    return "kal-farbe-eigen" if termine.ist_eigene_farbe(farbe) else f"kal-farbe-{farbe}"


@register.filter
def kal_stil(farbe: str) -> str:
    if not termine.ist_eigene_farbe(farbe):
        return ""
    return format_html(' style="--kal: {}"', farbe)


@register.filter
def kal_wert(farbe: str) -> str:
    return termine.farbwert(farbe)
