from django.conf import settings
from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path

from tracking import views
from tracking.run_views import run_detail

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("login/", LoginView.as_view(extra_context={"show_demo_login": settings.SHOW_DEMO_LOGIN}), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("imports/", views.upload, name="upload"),
    path("samples/<str:legacy_id>/", views.trace, name="trace"),
    path("runs/<str:legacy_id>/", run_detail, name="run"),
    path("deliveries/<int:pk>/check/", views.check, name="check"),
    path("deliveries/<int:pk>/release/", views.release, name="release"),
]
