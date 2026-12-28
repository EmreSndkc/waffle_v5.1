"""Öğretim üyesinin ders sayfaları. Hoca yalnızca kendi dersine erişir (başka ders → 404)."""
import csv

from django.contrib import messages
from django.core import signing
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .course_plan import plan_from_database, plan_from_form, plan_from_syllabus, save_plan
from .csv_import import REQUIRED_COLUMNS, build_preview, load_preview, parse_grade_csv, sign_preview
from .grading import GradeChange, StaleGradesError, apply_grade_changes, format_score, parse_score, recalculated
from .models import LO_PO_Mapping, ProgramOutcome, StudentGrade, User
from .permissions import courses_visible_to, role_required
from .services import POCalculatorService
from .syllabus import SyllabusError, parse_syllabus

WEIGHT_CHOICES = range(0, 6)  # 0 = eşleme yok
PREVIEW_ROWS = 300  # önizlemede gösterilen en çok satır; onayda hepsi yazılır


def get_own_course(request, course_id):
    return get_object_or_404(courses_visible_to(request.user), pk=course_id)


def enrolled_students(course):
    return User.objects.filter(
        role=User.Role.STUDENT, enrollments__course=course
    ).order_by('last_name', 'first_name', 'username')


@role_required(User.Role.INSTRUCTOR)
def grade_entry(request, course_id):
    """
    Öğrenci × değerlendirme not tablosu. Tüm tablo tek formdur: bir hücre bile
    hatalıysa hiçbir not kaydedilmez, hatalı hücreler işaretlenerek geri gösterilir.
    """
    course = get_own_course(request, course_id)
    assessments = list(course.assessments.order_by('id'))
    students = list(enrolled_students(course))
    current = {
        (g.student_id, g.assessment_id): g.score
        for g in StudentGrade.objects.filter(assessment__in=assessments, student__in=students)
    }

    changes, error_count, rows = [], 0, []
    for student in students:
        cells = []
        for assessment in assessments:
            name = f'g-{student.pk}-{assessment.pk}'
            saved = current.get((student.pk, assessment.pk))
            value, error = format_score(saved), None
            # Formda hiç gelmeyen hücreye dokunulmaz (sayfa açıkken eklenen öğrenci/değerlendirme)
            if request.method == 'POST' and name in request.POST:
                value = request.POST[name]
                try:
                    score = parse_score(value, assessment)
                    if score != saved:
                        changes.append(GradeChange(student.pk, assessment.pk, score))
                except ValueError as exc:
                    error = str(exc)
                    error_count += 1
            cells.append({'name': name, 'value': value, 'error': error, 'label': f'{student.username} {assessment.name}'})
        rows.append({'student': student, 'cells': cells})

    if request.method == 'POST':
        if error_count == 0:
            result = apply_grade_changes(changes)
            messages.success(request, f'Notlar kaydedildi: {result.summary()}')
            return redirect('grade_entry', course_id=course.pk)
        messages.error(request, f'{error_count} hücre hatalı. Hiçbir not kaydedilmedi.')

    return render(request, 'outcomes/grade_entry.html', {
        'course': course,
        'assessments': assessments,
        'rows': rows,
    })


@role_required(User.Role.INSTRUCTOR)
@require_POST
def grade_import(request, course_id):
    """
    CSV yükleme, 1. adım: dosya doğrulanır ve hangi notların değişeceği gösterilir, hiçbir şey
    yazılmaz. Tek bir satır bile hatalıysa önizleme yerine hatalar satır satır listelenir.
    """
    course = get_own_course(request, course_id)
    uploaded = request.FILES.get('file')
    if uploaded is None:
        messages.error(request, 'Önce bir CSV dosyası seçin.')
        return redirect('grade_entry', course_id=course.pk)

    parsed = parse_grade_csv(course, uploaded)
    if parsed.errors:
        return render(request, 'outcomes/grade_import_errors.html', {
            'course': course,
            'file_name': uploaded.name,
            'errors': parsed.errors,
        }, status=400)

    rows = build_preview(parsed.changes)
    if not rows:
        messages.info(request, f'{uploaded.name} içindeki notların hepsi zaten kayıtlı, değişecek bir şey yok.')
        return redirect('grade_entry', course_id=course.pk)

    overwritten = sum(row.old is not None for row in rows)
    return render(request, 'outcomes/grade_import_preview.html', {
        'course': course,
        'file_name': uploaded.name,
        'rows': rows[:PREVIEW_ROWS],
        'hidden_count': max(len(rows) - PREVIEW_ROWS, 0),
        'overwritten': overwritten,
        'added': len(rows) - overwritten,
        'unchanged': len(parsed.changes) - len(rows),
        'skipped': parsed.skipped,
        'token': sign_preview(rows, course, request.user, uploaded.name),
    })


@role_required(User.Role.INSTRUCTOR)
@require_POST
def grade_import_confirm(request, course_id):
    """CSV yükleme, 2. adım: önizlemesi onaylanan notları tek transaction içinde yazar."""
    course = get_own_course(request, course_id)
    try:
        changes, seen, file_name = load_preview(request.POST.get('token', ''), course, request.user)
        result = apply_grade_changes(changes, seen)
    except signing.BadSignature:  # süresi dolmuş imza da bu sınıftandır
        messages.error(request, 'Önizleme geçersiz ya da süresi doldu. Hiçbir not yazılmadı, dosyayı yeniden yükleyin.')
    except (StaleGradesError, ValidationError, IntegrityError):
        # Son ikisi: aynı not aynı anda başka bir istekle eklendi ya da tam puan küçültüldü
        messages.error(
            request,
            'Siz önizlemeye bakarken bu dersin notları değişti. Hiçbir not yazılmadı; '
            'güncel önizleme için dosyayı yeniden yükleyin.',
        )
    else:
        messages.success(request, f'{file_name} yüklendi: {result.summary()}')
    return redirect('grade_entry', course_id=course.pk)


@role_required(User.Role.INSTRUCTOR)
def grade_template(request, course_id):
    """Dersin öğrenci ve değerlendirmeleriyle dolu CSV şablonu (mevcut notlar dahil)."""
    course = get_own_course(request, course_id)
    assessments = list(course.assessments.order_by('id'))
    current = {
        (g.student_id, g.assessment_id): g.score
        for g in StudentGrade.objects.filter(assessment__in=assessments)
    }
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="{course.code.replace(" ", "_")}_notlar.csv"'
    response.write('\ufeff')  # Excel Türkçe karakterleri doğru açsın
    writer = csv.writer(response)
    writer.writerow(REQUIRED_COLUMNS)
    for student in enrolled_students(course):
        for assessment in assessments:
            writer.writerow([student.username, assessment.name, current.get((student.pk, assessment.pk), '')])
    return response


@transaction.atomic
def save_lo_po_weights(course, weights):
    """
    weights: {(lo_id, po_id): 0..5}. 0 eşlemeyi siler. Matris tek transaction'da yazılır,
    dersten etkilenen her öğrenci bir kez yeniden hesaplanır. Değişen hücre ve etkilenen öğrenci sayısını döner.
    """
    existing = {
        (m.learning_outcome_id, m.program_outcome_id): m
        for m in LO_PO_Mapping.objects.select_for_update().filter(learning_outcome__course=course)
    }
    changed = 0
    with POCalculatorService.deferred_recalculation() as affected:
        for (lo_id, po_id), weight in weights.items():
            mapping = existing.get((lo_id, po_id))
            if weight == (mapping.weight if mapping else 0):
                continue
            changed += 1
            if weight == 0:
                mapping.delete()
            elif mapping:
                mapping.weight = weight
                mapping.save()
            else:
                LO_PO_Mapping.objects.create(learning_outcome_id=lo_id, program_outcome_id=po_id, weight=weight)
    return changed, len(affected)


@role_required(User.Role.INSTRUCTOR)
def lo_po_matrix(request, course_id):
    """Dersin LO × PO ağırlık matrisi (0–5)."""
    course = get_own_course(request, course_id)
    outcomes = list(course.learning_outcomes.order_by('code'))
    program_outcomes = list(ProgramOutcome.objects.order_by('id'))

    if request.method == 'POST':
        weights, valid = {}, True
        for lo in outcomes:
            for po in program_outcomes:
                raw = request.POST.get(f'w-{lo.pk}-{po.pk}')
                if raw is None:
                    continue  # formda gelmeyen hücreye dokunma
                if raw in {str(choice) for choice in WEIGHT_CHOICES}:
                    weights[lo.pk, po.pk] = int(raw)
                else:
                    valid = False
        if valid:
            changed, students = save_lo_po_weights(course, weights)
            messages.success(request, f'Matris kaydedildi: {changed} ağırlık değişti. {recalculated(students)}'.strip())
        else:
            messages.error(request, 'Ağırlıklar 0 ile 5 arasında tam sayı olmalı. Hiçbir değişiklik kaydedilmedi.')
        return redirect('lo_po_matrix', course_id=course.pk)

    saved = {
        (m.learning_outcome_id, m.program_outcome_id): m.weight
        for m in LO_PO_Mapping.objects.filter(learning_outcome__course=course)
    }
    return render(request, 'outcomes/lo_po_matrix.html', {
        'course': course,
        'program_outcomes': program_outcomes,
        'choices': WEIGHT_CHOICES,
        'rows': [
            {'lo': lo, 'cells': [
                {'name': f'w-{lo.pk}-{po.pk}', 'weight': saved.get((lo.pk, po.pk), 0), 'label': f'{lo.code} {po.code}'}
                for po in program_outcomes
            ]}
            for lo in outcomes
        ],
    })


def render_plan(request, course, plan, source=None, warnings=(), status=200):
    program_outcomes = list(ProgramOutcome.objects.all())
    return render(request, 'outcomes/course_plan.html', {
        'course': course,
        'plan': plan,
        'source': source,
        'warnings': warnings,
        'columns': plan.outcomes,
        'assessment_rows': [
            (row, [(i, lo, row.shares.get(i, '')) for i, lo in enumerate(plan.outcomes)]) for row in plan.assessments
        ],
        'program_outcomes': program_outcomes,
        'po_rows': [
            (row, [(po, row.po_weights.get(po.pk, 0)) for po in program_outcomes]) for row in plan.outcomes
        ] if plan.has_po_weights else [],
        'choices': WEIGHT_CHOICES,
    }, status=status)


@role_required(User.Role.INSTRUCTOR)
def course_plan(request, course_id):
    """Dersin kazanımları, değerlendirmeleri ve yüzdeleri. Tek hata varsa hiçbir şey kaydedilmez."""
    course = get_own_course(request, course_id)
    if request.method != 'POST':
        plan = plan_from_database(course)
        if not plan.outcomes and not plan.assessments:
            plan.add_blank_rows(outcomes=3, assessments=2)
        return render_plan(request, course, plan)

    plan = plan_from_form(course, request.POST)
    if 'add' in request.POST:  # satır ekleme: yazılanlar korunur, hiçbir şey kaydedilmez
        plan.add_blank_rows(**{request.POST['add']: 1} if request.POST['add'] in ('outcomes', 'assessments') else {})
        return render_plan(request, course, plan, source=request.POST.get('source'))
    if not plan.errors:
        try:
            save_plan(course, plan)
        except IntegrityError:
            plan.errors.append('Aynı kod ya da ad başka bir satırda kayıtlı. Kodları değiştirip yeniden deneyin.')
        else:
            messages.success(request, 'Ders planı kaydedildi. PO puanları yeni plana göre hesaplandı.')
            return redirect('course_plan', course_id=course.pk)
    return render_plan(request, course, plan, source=request.POST.get('source'), status=400)


@role_required(User.Role.INSTRUCTOR)
@require_POST
def syllabus_import(request, course_id):
    """Syllabus PDF'ini okuyup plan sayfasını dolu gösterir. Hoca kaydedene kadar hiçbir şey yazılmaz."""
    course = get_own_course(request, course_id)
    uploaded = request.FILES.get('file')
    if uploaded is None:
        messages.error(request, 'Önce bir PDF dosyası seçin.')
        return redirect('course_plan', course_id=course.pk)
    try:
        syllabus = parse_syllabus(uploaded)
    except SyllabusError as exc:
        messages.error(request, f'{uploaded.name} okunamadı. {exc}')
        return redirect('course_plan', course_id=course.pk)

    warnings = []
    if not syllabus.mentions(course.code):
        warnings.append(f'Dosyada {course.code} kodu geçmiyor. Doğru dersin syllabus\'ını yüklediğinizden emin olun.')
    # Okunamayan bölüm sessizce boş kalmasın: hoca eksik planı fark etmeden kaydedebilir
    if not syllabus.outcomes:
        warnings.append('Ders kazanımları okunamadı. Aşağıdan elle ekleyin.')
    if not syllabus.assessments:
        warnings.append('Değerlendirmeler okunamadı. Aşağıdan elle ekleyin.')
    if not syllabus.po_weights:
        warnings.append('Program çıktılarına katkı tablosu okunamadı. Planı kaydettikten sonra LO→PO matrisi sayfasından elle girin.')
    return render_plan(request, course, plan_from_syllabus(course, syllabus), source=uploaded.name, warnings=warnings)
