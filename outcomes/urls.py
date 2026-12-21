from django.urls import path

from . import views

urlpatterns = [
    path('', views.home, name='home'),
    path('ogrenci/', views.student_dashboard, name='student_dashboard'),
    path('hoca/', views.instructor_dashboard, name='instructor_dashboard'),
    path('bolum/', views.department_dashboard, name='department_dashboard'),
]
