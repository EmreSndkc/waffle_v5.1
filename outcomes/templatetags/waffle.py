from django import template

from outcomes.grading import format_score
from outcomes.reports import PASS_THRESHOLD

register = template.Library()


@register.filter
def heat(score):
    """PO puanını renk basamağına çevirir: h0 (<50) … h5 (90+), veri yoksa hn."""
    if score is None:
        return 'hn'
    return f'h{min(max((int(score) - 40) // 10, 0), 5)}'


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


@register.inclusion_tag('outcomes/_strip.html')
def po_strip(cells):
    """cells: [(PO kodu, puan ya da None), ...]"""
    return {'cells': cells}


@register.inclusion_tag('outcomes/_heat_legend.html')
def heat_legend():
    return {'steps': [('h0', '50 altı'), ('h1', '50–59'), ('h2', '60–69'), ('h3', '70–79'),
                      ('h4', '80–89'), ('h5', '90 ve üstü'), ('hn', 'veri yok')]}
