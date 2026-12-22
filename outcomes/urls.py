from django.urls import path

from . import instructor_views, views

urlpatterns = [
    path('', views.home, name='home'),
    path('ogrenci/', views.student_dashboard, name='student_dashboard'),
    path('hoca/', views.instructor_dashboard, name='instructor_dashboard'),
    path('hoca/ders/<int:course_id>/notlar/', instructor_views.grade_entry, name='grade_entry'),
    path('bolum/', views.department_dashboard, name='department_dashboard'),
]
