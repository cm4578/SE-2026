from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("register/", views.register, name="register"),
    path("login/", views.LoginView.as_view(), name="login"),
    path("logout/", views.LogoutView.as_view(), name="logout"),
    path("profile/", views.profile, name="profile"),
    path("profile/deletion/", views.request_deletion, name="request_deletion"),
    path(
        "profile/deletion/<uuid:request_id>/withdraw/",
        views.withdraw_deletion,
        name="withdraw_deletion",
    ),
    path("email/sent/", views.verification_sent, name="verification_sent"),
    path("email/resend/", views.resend_verification, name="resend_verification"),
    path("email/verify/<str:token>/", views.verify_email, name="verify_email"),
]
