"""
URL yapılandırması.

  /                 → rolüne göre panel (outcomes.urls)
  /giris/, /cikis/  → Django'nun hazır giriş/çıkış ekranları
  /admin/           → yönetim paneli (yönetici, bölüm başkanı, öğretim üyesi)
"""
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

urlpatterns = [
    path('giris/', auth_views.LoginView.as_view(redirect_authenticated_user=True), name='login'),
    path('cikis/', auth_views.LogoutView.as_view(), name='logout'),
    path('admin/', admin.site.urls),
    path('', include('outcomes.urls')),
]
