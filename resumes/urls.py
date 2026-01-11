from django.urls import path, include
from rest_framework.routers import DefaultRouter
from rest_framework.authtoken.views import obtain_auth_token
from . import views

router = DefaultRouter()
router.register(r'resumes', views.ResumeViewSet, basename='resume')

urlpatterns = [
    # Production frontend pages
    path('', views.landing, name='landing'),
    path('login/', views.login_page, name='login_page'),
    path('signup/', views.signup_page, name='signup_page'),
    path('app/', views.app_dashboard, name='app_dashboard'),
    path('app/key/', views.app_key, name='app_key'),
    path('app/roast/', views.app_roast, name='app_roast'),

    # (Optional) keep old single-page frontend accessible
    path('legacy-frontend/', views.frontend, name='frontend'),

    # API endpoints
    path('api/auth/register/', views.RegisterView.as_view(), name='register'),
    path('api/auth/login/', obtain_auth_token, name='login'),
    path('api/auth/gemini-key/', views.GeminiKeyView.as_view(), name='gemini_key'),
    path('api/', include(router.urls)),
    path('api/resumes/<int:pk>/roast/', views.roast_resume, name='roast_resume'),
]
