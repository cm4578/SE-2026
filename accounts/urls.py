from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("register/", views.register, name="register"),
    path("login/", views.LoginView.as_view(), name="login"),
    # 登出只接受 POST，登出後回首頁（LOGOUT_REDIRECT_URL），不顯示提示（PO 決定 Q80）。
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("email/sent/", views.verification_sent, name="verification_sent"),
    path("email/resend/", views.resend_verification, name="resend_verification"),
    path("email/verify/<str:token>/", views.verify_email, name="verify_email"),
]
