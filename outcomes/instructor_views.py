"""Öğretim üyesinin ders sayfaları. Hoca yalnızca kendi dersine erişir (başka ders → 404)."""
import csv

from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .csv_import import REQUIRED_COLUMNS, parse_grade_csv
from .grading import GradeChange, apply_grade_changes, parse_score
from .models import StudentGrade, User
from .permissions import courses_visible_to, role_required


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
            value, error = ('' if saved is None else f'{saved:f}'), None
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
            messages.success(request, f'Notlar kaydedildi: {result.summary()}.')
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
    """CSV yükleme: tek bir satır bile hatalıysa hiçbir not yazılmaz, hatalar satır satır gösterilir."""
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

    result = apply_grade_changes(parsed.changes)
    note = f' Notu boş {parsed.skipped} satır atlandı.' if parsed.skipped else ''
    messages.success(request, f'{uploaded.name} yüklendi: {result.summary()}.{note}')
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
