from django.urls import path
from . import views

urlpatterns = [
    path("login/", views.login_view, name="login"),
    path("register/", views.register_view, name="register"),
    path("otp/", views.otp_verify_view, name="otp_verify"),
    path("otp/resend/", views.otp_resend_view, name="otp_resend"),
    path("logout/", views.logout_view, name="logout"),
    path("api/budget/", views.budget_get, name="budget_get"),
    path("api/budget/update/", views.budget_update, name="budget_update"),
]
