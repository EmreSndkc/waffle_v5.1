"""
Öğrencinin akış haritası: notlar → ders kazanımları → program çıktıları.

Her çizgi hesaptaki bir ağırlıktır; kalınlaştıkça o notun ya da kazanımın payı büyür. Burada
yalnızca konumlar hesaplanır, puanlar servisten hazır gelir. Çizimi _flow_map.html yapar.
"""
import textwrap
from collections import defaultdict

from .grading import format_score
from .models import Assessment_LO_Mapping, LearningOutcome

WIDTH, ROW, TOP = 1240, 46, 44
GRADE_RIGHT, LO_LEFT, LO_RIGHT, PO_LEFT = 250, 430, 720, 910
PO_BAR = 236  # 100 puanın genişliği


def _centers(count, height):
    """count satırı sütun yüksekliğine eşit aralıkla dağıtır."""
    step = height / max(count, 1)
    return [TOP + step * (index + .5) for index in range(count)]


def _link(source, target, x1, y1, x2, y2, width, course):
    middle = (x1 + x2) / 2
    return {
        'source': source, 'target': target, 'course': course,
        # str(float) noktalıdır; Türkçe yerel ayarın virgülü SVG'yi bozardı
        'path': f'M{x1} {y1:.1f}C{middle} {y1:.1f} {middle} {y2:.1f} {x2} {y2:.1f}',
        'width': f'{width:.1f}',
    }


def student_flow(profile, grades_by_course):
    """profile ve grades_by_course: reports.student_report ile aynı veriler. Not yoksa None döner."""
    grades = [(course, grade) for course, course_grades in grades_by_course for grade in course_grades]
    if not grades:
        return None

    lo_scores, lo_weights = {}, defaultdict(dict)  # kazanım puanları profildeki kaynaklardan okunur
    for row in profile:
        for source in row['sources']:
            lo_scores[source['lo'].pk] = source['score']
            lo_weights[source['lo'].pk][row['po'].pk] = source['weight']
    outcomes = list(LearningOutcome.objects.filter(pk__in=lo_scores).select_related('course')
                    .order_by('course__code', 'code'))

    height = ROW * max(len(grades), len(outcomes), len(profile))
    grade_y = dict(zip([grade.assessment_id for _, grade in grades], _centers(len(grades), height)))
    lo_y = dict(zip([lo.pk for lo in outcomes], _centers(len(outcomes), height)))
    po_y = dict(zip([row['po'].pk for row in profile], _centers(len(profile), height)))

    shares = defaultdict(dict)
    for assessment_id, lo_id, weight in Assessment_LO_Mapping.objects.filter(
        assessment__in=grade_y, learning_outcome__in=lo_y,
    ).values_list('assessment_id', 'learning_outcome_id', 'weight'):
        shares[lo_id][assessment_id] = weight

    links = []
    for lo in outcomes:
        total = sum(shares[lo.pk].values())
        for assessment_id, weight in shares[lo.pk].items():
            links.append(_link(f'a{assessment_id}', f'l{lo.pk}', GRADE_RIGHT, grade_y[assessment_id],
                               LO_LEFT, lo_y[lo.pk], 2 + 10 * float(weight / total), lo.course))
        for po_id, weight in lo_weights[lo.pk].items():
            links.append(_link(f'l{lo.pk}', f'p{po_id}', LO_RIGHT, lo_y[lo.pk],
                               PO_LEFT - 8, po_y[po_id], 1.5 + 2.5 * weight, lo.course))

    grade_nodes, previous = [], None
    for course, grade in grades:
        full = grade.assessment.max_score
        grade_nodes.append({
            'id': f'a{grade.assessment_id}', 'course': course, 'first': course != previous,
            'y': f'{grade_y[grade.assessment_id]:.1f}', 'name': textwrap.shorten(grade.assessment.name, 17, placeholder='…'),
            'title': f'{course.code} {grade.assessment.name}',
            'score': format_score(grade.score) + ('' if full == 100 else f'/{format_score(full)}'),
        })
        previous = course
    lo_nodes = [{
        'id': f'l{lo.pk}', 'course': lo.course, 'y': f'{lo_y[lo.pk]:.1f}', 'score': lo_scores[lo.pk],
        'title': f'{lo.course.code} {lo.code}: {lo.description}',
        'lines': textwrap.wrap(lo.description.rstrip('.'), 31, max_lines=2, placeholder='…'),
    } for lo in outcomes]
    po_nodes = [{
        'id': f"p{row['po'].pk}", 'po': row['po'], 'score': row['score'], 'y': f"{po_y[row['po'].pk]:.1f}",
        'fill': None if row['score'] is None else f"{PO_BAR * float(row['score']) / 100:.1f}",
    } for row in profile]
    return {
        'width': WIDTH, 'height': TOP + height + 6, 'links': links,
        'grades': grade_nodes, 'outcomes': lo_nodes, 'program': po_nodes,
    }
