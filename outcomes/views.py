from django.contrib.auth.decorators import login_required
from django.db.models import Avg, Count, Q
from django.shortcuts import redirect, render

from .models import ProgramOutcome, StudentGrade, StudentPOSnapshot, User
from .permissions import HOME_BY_ROLE, courses_visible_to, role_required


@login_required
def home(request):
    """Giriş yapan kullanıcıyı rolüne ait panele yönlendirir."""
    if request.user.is_superuser:
        return redirect('admin:index')
    return redirect(HOME_BY_ROLE.get(request.user.role, 'login'))


@role_required(User.Role.STUDENT)
def student_dashboard(request):
    snapshots = (
        StudentPOSnapshot.objects.filter(student=request.user)
        .select_related('program_outcome')
        .order_by('program_outcome_id')
    )
    grades = (
        StudentGrade.objects.filter(student=request.user)
        .select_related('assessment__course')
        .order_by('assessment__course__code', 'assessment_id')
    )
    return render(request, 'outcomes/student_dashboard.html', {
        'snapshots': snapshots,
        'grades': grades,
        'courses': courses_visible_to(request.user).order_by('code'),
    })


@role_required(User.Role.INSTRUCTOR)
def instructor_dashboard(request):
    courses = courses_visible_to(request.user).annotate(
        student_count=Count('enrollments', distinct=True),
        assessment_count=Count('assessments', distinct=True),
        grade_count=Count('assessments__grades', distinct=True),
    ).order_by('code')
    for course in courses:
        # Girilmesi gereken not sayısı = öğrenci × değerlendirme
        course.expected_grades = course.student_count * course.assessment_count
    return render(request, 'outcomes/instructor_dashboard.html', {'courses': courses})


@role_required(User.Role.DEPT_HEAD)
def department_dashboard(request):
    # NULL (veri yok) puanlar ortalamaya katılmaz
    po_summary = ProgramOutcome.objects.annotate(
        average=Avg('student_snapshots__score'),
        students_with_data=Count('student_snapshots', filter=Q(student_snapshots__score__isnull=False)),
    ).order_by('id')
    courses = courses_visible_to(request.user).select_related('instructor').annotate(
        student_count=Count('enrollments', distinct=True),
    ).order_by('code')
    return render(request, 'outcomes/department_dashboard.html', {
        'po_summary': po_summary,
        'courses': courses,
        'student_total': User.objects.filter(role=User.Role.STUDENT).count(),
    })
