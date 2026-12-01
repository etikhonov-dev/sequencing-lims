from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path

from tracking import views

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("login/", LoginView.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("imports/", views.upload, name="upload"),
    path("samples/<str:legacy_id>/", views.trace, name="trace"),
    path("deliveries/<int:pk>/check/", views.check, name="check"),
    path("deliveries/<int:pk>/release/", views.release, name="release"),
]
