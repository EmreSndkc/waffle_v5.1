from django import template
from django.contrib import admin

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



# Yönetim ana sayfası: (başlık, açıklama, {model: ne işe yarar}). Listede olmayan model son gruba düşer.
ADMIN_GROUPS = [
    ('Kişiler', 'Kim giriş yapabilir ve hangi sayfayı görür?', {
        'User': 'Öğrenci, hoca ve bölüm başkanı hesapları. Rol, açılan sayfayı belirler.',
        'Enrollment': 'Hangi öğrenci hangi dersi alıyor. Kayıtlı olmayan öğrenciye not girilemez.',
    }),
    ('Dersler ve çıktılar', 'Bölümün değişmeyen çatısı.', {
        'Course': 'Dersin kodu, dönemi ve hocası. Hoca yalnızca kendisine atanan dersi görür.',
        'ProgramOutcome': 'Bölümün 11 program çıktısı. Bütün puanlar bunlarda toplanır.',
    }),
]
ADMIN_REST = ('Hesabın ayrıntıları', 'Hocalar bunları kendi sayfalarından girer. Burası yalnızca kontrol ve düzeltme içindir.')


@register.simple_tag(takes_context=True)
def admin_groups(context, app_list):
    """Django'nun app_list'ini (yalnızca yetkili olunan modeller) anlamlı gruplara ayırır, kayıt sayısını ekler."""
    models = {model['object_name']: model for app in app_list for model in app['models']}
    for model in models.values():
        model_admin = admin.site.get_model_admin(model['model'])
        model['count'] = model_admin.get_queryset(context['request']).count()
    groups = []
    for title, text, notes in ADMIN_GROUPS:
        found = [{**models.pop(name), 'note': note} for name, note in notes.items() if name in models]
        if found:
            groups.append({'title': title, 'text': text, 'models': found})
    return {'main': groups, 'rest': {'title': ADMIN_REST[0], 'text': ADMIN_REST[1], 'models': list(models.values())}}
