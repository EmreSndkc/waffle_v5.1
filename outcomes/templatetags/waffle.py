from django import template

from outcomes.grading import format_score
from outcomes.reports import PASS_THRESHOLD

register = template.Library()


@register.filter
def css(score):
    """Genişlik/konum için nokta ayraçlı sayı (Türkçe yerel ayar "85,5" yazar, CSS bunu okumaz)."""
    return f'{float(score):.1f}'


@register.filter
def is_low(score):
    return score is not None and score < PASS_THRESHOLD


@register.filter
def grade(score):
    """66.00 → "66", 72.50 → "72,5" """
    return format_score(score)


@register.filter
def course_color(course):
    """Dersin rengi (app.css'teki c0–c7). Derse bağlıdır, sayfadan sayfaya değişmez."""
    return f'c{(course.pk - 1) % 8}'


@register.inclusion_tag('outcomes/_strip.html')
def po_strip(cells):
    """cells: [(PO kodu, puan ya da None), ...]"""
    return {'cells': cells}

