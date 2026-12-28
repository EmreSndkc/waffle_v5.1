from django.urls import path

from . import instructor_views, views

urlpatterns = [
    path('', views.home, name='home'),
    path('saglik/', views.health, name='health'),
    path('ogrenci/', views.student_dashboard, name='student_dashboard'),
    path('ogrenci/dersler/', views.student_courses, name='student_courses'),
    path('ogrenci/dersler/<int:course_id>/', views.student_course, name='student_course'),
    path('ogrenci/bilgilerim/', views.student_info, name='student_info'),
    path('hoca/', views.instructor_dashboard, name='instructor_dashboard'),
    path('hoca/ders/<int:course_id>/notlar/', instructor_views.grade_entry, name='grade_entry'),
    path('hoca/ders/<int:course_id>/notlar/yukle/', instructor_views.grade_import, name='grade_import'),
    path('hoca/ders/<int:course_id>/notlar/yukle/onayla/', instructor_views.grade_import_confirm,
         name='grade_import_confirm'),
    path('hoca/ders/<int:course_id>/notlar/sablon.csv', instructor_views.grade_template, name='grade_template'),
    path('hoca/ders/<int:course_id>/plan/', instructor_views.course_plan, name='course_plan'),
    path('hoca/ders/<int:course_id>/plan/syllabus/', instructor_views.syllabus_import, name='syllabus_import'),
    path('hoca/ders/<int:course_id>/lo-po/', instructor_views.lo_po_matrix, name='lo_po_matrix'),
    path('bolum/', views.department_dashboard, name='department_dashboard'),
    path('bolum/ogrenciler/', views.student_list, name='student_list'),
    path('bolum/ogrenciler/<int:student_id>/', views.student_detail, name='student_detail'),
]
