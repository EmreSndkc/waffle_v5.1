"""Okuma tarafı: ekranlarda ve raporlarda gösterilen PO özetleri. Veritabanına yazmaz."""
from collections import defaultdict
from decimal import Decimal

from django.db.models import Avg, Count, Q

from .flow import student_flow
from .models import Assessment, CoursePOSummary, LO_PO_Mapping, ProgramOutcome, StudentGrade, StudentPOSnapshot
from .services import POCalculatorService
from .summaries import PO_AVERAGES_KEY, cached

# Bir PO'nun "karşılandı" sayıldığı alt sınır (100 üzerinden)
PASS_THRESHOLD = Decimal('60')
# Bu kadar çıktıda eşiğin altında kalan öğrenci erken uyarı listesine girer
RISK_LIMIT = 3
# Sınıf ortalaması bundan az notla gösterilmez; yoksa bir arkadaşın notu tahmin edilebilir
MIN_CLASS_SIZE = 5


def department_po_averages():
    """
    {po_id: bölüm ortalaması ya da None}. Verisi olmayan öğrenci ortalamaya katılmaz.
    Her öğrenci sayfasında gerektiği için cache'lenir; not değişince silinir (bkz. summaries.py).
    """
    return cached(PO_AVERAGES_KEY, lambda: dict(
        StudentPOSnapshot.objects.values('program_outcome')
        .annotate(average=Avg('score')).values_list('program_outcome', 'average')
    ))


def score_shares(sources):
    """
    Puanın yüzde kaçı hangi dersten geldi: her kazanımın ağırlık × puanı ÷ toplam, ders ders toplanır.
    Tam sayıya yuvarlanan yüzdelerin toplamı hep 100 olur (artan, küsuratı en büyük derslere verilir).
    """
    parts = {}
    for source in sources:
        course = source['lo'].course
        parts[course] = parts.get(course, 0) + source['weight'] * source['score']
    total = sum(parts.values())
    if not total:
        return []
    exact = {course: 100 * part / total for course, part in parts.items()}
    percents = {course: int(value) for course, value in exact.items()}
    by_fraction = sorted(exact, key=lambda course: exact[course] - percents[course], reverse=True)
    for course in by_fraction[:100 - sum(percents.values())]:
        percents[course] += 1
    return [{'course': course, 'percent': percent} for course, percent in percents.items()]


def students_at_risk(threshold):
    """En az RISK_LIMIT çıktıda eşiğin altında kalan öğrencilerin kimlikleri (GROUP BY ... HAVING)."""
    return (
        StudentPOSnapshot.objects.filter(score__lt=threshold).values('student')
        .annotate(low_count=Count('pk')).filter(low_count__gte=RISK_LIMIT)
    )


def student_po_profile(student):
    """
    Öğrencinin 11 PO'su: kayıtlı puan, bölüm ortalaması ve puanı oluşturan LO'lar.
    Puan snapshot'tan okunur; sources yalnızca puanın nereden geldiğini açıklar.
    """
    scores = dict(StudentPOSnapshot.objects.filter(student=student).values_list('program_outcome', 'score'))
    averages = department_po_averages()
    lo_scores = POCalculatorService.calculate_lo_scores(student)

    sources = defaultdict(list)
    mappings = (
        LO_PO_Mapping.objects.filter(learning_outcome__in=lo_scores)
        .select_related('learning_outcome__course')
        .order_by('learning_outcome__course__code', 'learning_outcome__code')
    )
    for mapping in mappings:
        lo = mapping.learning_outcome
        sources[mapping.program_outcome_id].append({'lo': lo, 'weight': mapping.weight, 'score': lo_scores[lo.pk]})

    return [
        {'po': po, 'score': scores.get(po.pk), 'average': averages.get(po.pk),
         'sources': sources[po.pk], 'shares': score_shares(sources[po.pk])}
        for po in ProgramOutcome.objects.all()
    ]


def student_grades_by_course(student):
    """[(ders, [notlar])]: kayıtlı olunan ama notu olmayan ders de listelenir."""
    grades = defaultdict(list)
    for grade in StudentGrade.objects.filter(student=student).select_related('assessment').order_by('assessment_id'):
        grades[grade.assessment.course_id].append(grade)
    return [(course, grades[course.pk]) for course in student.enrolled_courses.order_by('code')]


def student_report(student):
    """Öğrenci profili / yazdırılabilir rapor sayfasının verisi."""
    profile = student_po_profile(student)
    grades_by_course = student_grades_by_course(student)
    measured = [row for row in profile if row['score'] is not None]
    return {
        'student': student,
        'profile': profile,
        'grades_by_course': grades_by_course,
        'flow': student_flow(profile, grades_by_course),
        'measured_count': len(measured),
        'best': max(measured, key=lambda row: row['score'], default=None),
        'low': [row for row in measured if row['score'] < PASS_THRESHOLD],
        'threshold': PASS_THRESHOLD,
    }


def student_assessments(student, courses):
    """{ders_id: [değerlendirme]}: her birinde öğrencinin notu (grade) ve sınıf ortalaması (class_average)."""
    grades = {grade.assessment_id: grade for grade in StudentGrade.objects.filter(student=student)}
    rows = defaultdict(list)
    assessments = Assessment.objects.filter(course__in=courses).annotate(
        average=Avg('grades__score'), graded=Count('grades'),
    ).order_by('id')
    for assessment in assessments:
        assessment.grade = grades.get(assessment.pk)
        assessment.class_average = assessment.average if assessment.graded >= MIN_CLASS_SIZE else None
        rows[assessment.course_id].append(assessment)
    return rows


def student_course_detail(student, course):
    """Ders planının öğrenciye görünen hâli: değerlendirmeler, kazanımlar ve program çıktılarına katkıları."""
    scores = POCalculatorService.calculate_lo_scores(student)
    assessments = student_assessments(student, [course])[course.pk]
    shares = defaultdict(list)
    outcomes = list(course.learning_outcomes.prefetch_related('assessment_mappings', 'po_mappings__program_outcome'))
    for outcome in outcomes:
        outcome.score = scores.get(outcome.pk)
        outcome.feeds = sorted(outcome.po_mappings.all(), key=lambda mapping: mapping.program_outcome_id)
        for mapping in outcome.assessment_mappings.all():
            shares[mapping.assessment_id].append((outcome.code, mapping.weight * 100))
    for assessment in assessments:
        assessment.shares = shares[assessment.pk]
    return {'course': course, 'assessments': assessments, 'outcomes': outcomes}


def course_po_cells(courses):
    """{ders_id: [(PO, özet ya da None), ...]}: her ders için 11 hücre, materialized view'dan okunur."""
    outcomes = list(ProgramOutcome.objects.all())
    summary = {
        (row.course_id, row.program_outcome_id): row for row in CoursePOSummary.objects.filter(course__in=courses)
    }
    return {course.pk: [(po, summary.get((course.pk, po.pk))) for po in outcomes] for course in courses}


def strip_cells(cells):
    """course_po_cells satırını po_strip etiketinin beklediği (kod, puan) ikililerine çevirir."""
    return [(po.code, row.average if row else None) for po, row in cells]


def po_overview(threshold):
    """Her PO: bölüm ortalaması, puanı olan öğrenci sayısı ve eşiğin altında kalanlar."""
    rows = ProgramOutcome.objects.annotate(
        average=Avg('student_snapshots__score'),
        measured=Count('student_snapshots__score'),
        below=Count('student_snapshots', filter=Q(student_snapshots__score__lt=threshold)),
    ).order_by('id')
    for row in rows:
        row.below_percent = round(100 * row.below / row.measured) if row.measured else 0
    return rows
