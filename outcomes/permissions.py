"""
Rol bazlı erişim kuralları.

Kural tek yerde tutulur; hem sayfalar (views) hem Django admin paneli buradaki
fonksiyonları kullanır:
  - Sistem yöneticisi ve bölüm başkanı tüm dersleri görür.
  - Öğretim üyesi yalnızca kendisine atanmış dersleri görür.
  - Öğrenci yalnızca kayıtlı olduğu dersleri ve kendi PO profilini görür.
"""
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

from .models import Course, User

# Rol → giriş yapınca açılan sayfa (URL adı)
HOME_BY_ROLE = {
    User.Role.STUDENT: 'student_dashboard',
    User.Role.INSTRUCTOR: 'instructor_dashboard',
    User.Role.DEPT_HEAD: 'department_dashboard',
    User.Role.ADMIN: 'admin:index',
}


def sees_all_courses(user) -> bool:
    return user.is_superuser or user.role in (User.Role.ADMIN, User.Role.DEPT_HEAD)


def is_scoped_instructor(user) -> bool:
    """Admin panelinde verisi kendi derslerine daraltılan kullanıcı mı?"""
    return not sees_all_courses(user) and user.role == User.Role.INSTRUCTOR


def courses_visible_to(user):
    if sees_all_courses(user):
        return Course.objects.all()
    if user.role == User.Role.INSTRUCTOR:
        return Course.objects.filter(instructor=user)
    if user.role == User.Role.STUDENT:
        return Course.objects.filter(enrollments__student=user)
    return Course.objects.none()


def role_required(*roles):
    """
    Sayfayı yalnızca verilen rollere açar. Giriş yapmamış kullanıcı giriş sayfasına,
    yetkisi olmayan kullanıcı 403 sayfasına gider.
    """
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapper(request, *args, **kwargs):
            if request.user.role not in roles:
                raise PermissionDenied('Bu sayfayı görüntüleme yetkiniz yok.')
            return view(request, *args, **kwargs)
        return wrapper
    return decorator
