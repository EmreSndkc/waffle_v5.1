import os
from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, F, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render

from .models import ProgramOutcome, StudentPOSnapshot, User
from .permissions import HOME_BY_ROLE, courses_visible_to, role_required
from .replication import read_from_replica
from .reports import (
    PASS_THRESHOLD, RISK_LIMIT, course_po_cells, po_overview, strip_cells, student_assessments,
    student_course_detail, student_report, students_at_risk,
)


@read_from_replica
def health(request):
    """
    Sağlık adresi: veritabanı okunabiliyorsa 200, okunamıyorsa 503 (ReplicationMiddleware).
    commit: yayındaki sürüm; CD, yeni sürümün gerçekten açıldığını buradan anlar.
    """
    User.objects.exists()
    return JsonResponse({'status': 'ok', 'commit': os.environ.get('RENDER_GIT_COMMIT', '')})


@read_from_replica
@login_required
def home(request):
    """Giriş yapan kullanıcıyı rolüne ait panele yönlendirir."""
    if request.user.is_superuser:
        return redirect('admin:index')
    return redirect(HOME_BY_ROLE.get(request.user.role, 'login'))


@read_from_replica
@role_required(User.Role.STUDENT)
def student_dashboard(request):
    return render(request, 'outcomes/student_dashboard.html', student_report(request.user))


@read_from_replica
@role_required(User.Role.STUDENT)
def student_courses(request):
    courses = list(courses_visible_to(request.user).select_related('instructor').order_by('code'))
    assessments = student_assessments(request.user, courses)
    return render(request, 'outcomes/student_courses.html', {
        'courses': [(course, assessments[course.pk]) for course in courses],
    })


@read_from_replica
@role_required(User.Role.STUDENT)
def student_course(request, course_id):
    """Kayıtlı olmadığı ders öğrenci için yoktur (404)."""
    course = get_object_or_404(courses_visible_to(request.user).select_related('instructor'), pk=course_id)
    return render(request, 'outcomes/student_course.html', student_course_detail(request.user, course))


@read_from_replica
@role_required(User.Role.STUDENT)
def student_info(request):
    enrollments = request.user.enrollments.select_related('course__instructor').order_by('course__code')
    return render(request, 'outcomes/student_info.html', {'enrollments': enrollments})


@read_from_replica
@role_required(User.Role.INSTRUCTOR)
def instructor_dashboard(request):
    courses = courses_visible_to(request.user).annotate(
        student_count=Count('enrollments', distinct=True),
        assessment_count=Count('assessments', distinct=True),
        grade_count=Count('assessments__grades', distinct=True),
    ).order_by('code')
    cells = course_po_cells(courses)
    for course in courses:
        course.po_cells = strip_cells(cells[course.pk])
        # Girilmesi gereken not sayısı = öğrenci × değerlendirme
        course.expected_grades = course.student_count * course.assessment_count
        course.missing_grades = max(course.expected_grades - course.grade_count, 0)
        course.progress = min(100 * course.grade_count // max(course.expected_grades, 1), 100)
    return render(request, 'outcomes/instructor_dashboard.html', {'courses': courses})


def parse_threshold(raw):
    """Adresteki ?esik= değeri; 0–100 arası tam sayı değilse varsayılan eşik."""
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return PASS_THRESHOLD
    return Decimal(value) if 0 <= value <= 100 else PASS_THRESHOLD


@read_from_replica
@role_required(User.Role.DEPT_HEAD)
def department_dashboard(request):
    courses = list(courses_visible_to(request.user).select_related('instructor').annotate(
        student_count=Count('enrollments', distinct=True),
    ).order_by('code'))
    cells = course_po_cells(courses)
    overview = list(po_overview(PASS_THRESHOLD))
    return render(request, 'outcomes/department_dashboard.html', {
        'overview': overview,
        'uncovered': [po for po in overview if not po.measured],
        'heatmap': [(course, cells[course.pk]) for course in courses],
        'at_risk': students_at_risk(PASS_THRESHOLD).count(),
        'risk_limit': RISK_LIMIT,
        'student_total': User.objects.filter(role=User.Role.STUDENT).count(),
        'threshold': PASS_THRESHOLD,
    })


@read_from_replica
@role_required(User.Role.DEPT_HEAD)
def student_list(request):
    """
    Öğrenci arama. ?po= seçilirse o PO'da eşiğin altındakiler, en düşükten başlayarak;
    ?risk=1 ise birçok çıktıda birden eşiğin altında kalanlar, en çoktan başlayarak.
    """
    outcomes = list(ProgramOutcome.objects.all())
    query = request.GET.get('q', '').strip()
    threshold = parse_threshold(request.GET.get('esik'))
    risk = request.GET.get('risk') == '1'
    selected = None if risk else next((po for po in outcomes if po.code == request.GET.get('po')), None)

    students = User.objects.filter(role=User.Role.STUDENT)
    for word in query.split():
        students = students.filter(
            Q(first_name__icontains=word) | Q(last_name__icontains=word) | Q(student_number__startswith=word)
        )
    if risk:
        students = students.filter(pk__in=students_at_risk(threshold).values('student')).annotate(
            low_count=Count('po_snapshots', filter=Q(po_snapshots__score__lt=threshold)),
        ).order_by('-low_count', 'last_name', 'first_name', 'pk')
    elif selected:
        students = students.filter(
            po_snapshots__program_outcome=selected, po_snapshots__score__lt=threshold,
        ).annotate(selected_score=F('po_snapshots__score')).order_by('selected_score', 'pk')
    else:
        students = students.order_by('last_name', 'first_name', 'pk')

    page = Paginator(students, 25).get_page(request.GET.get('sayfa'))
    scores = {
        (s.student_id, s.program_outcome_id): s.score
        for s in StudentPOSnapshot.objects.filter(student__in=[student.pk for student in page])
    }
    params = request.GET.copy()
    params.pop('sayfa', None)
    return render(request, 'outcomes/student_list.html', {
        'page': page,
        'rows': [(s, [(po.code, scores.get((s.pk, po.pk))) for po in outcomes]) for s in page],
        'outcomes': outcomes,
        'selected': selected,
        'risk': risk,
        'risk_limit': RISK_LIMIT,
        'threshold': threshold,
        'query': query,
        'params': params.urlencode(),
    })


@read_from_replica
@role_required(User.Role.DEPT_HEAD)
def student_detail(request, student_id):
    """Öğrencinin gördüğü PO profilinin aynısı; toplantı ya da dosya için yazdırılabilir."""
    student = get_object_or_404(User, pk=student_id, role=User.Role.STUDENT)
    return render(request, 'outcomes/student_detail.html', student_report(student))
