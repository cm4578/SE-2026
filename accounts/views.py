from urllib.parse import urlsplit
from uuid import uuid4

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import (
    require_http_methods,
    require_POST,
    require_safe,
)

from config.notices import pop_notice

from .emails import send_verification_email
from .forms import LoginForm, ProfileForm, RegistrationForm
from .models import EmailVerification, User, VerificationResult

# 驗證失敗時附重寄入口的結果（PO 決定 Q74）。
RESENDABLE_RESULTS = {
    VerificationResult.EXPIRED,
    VerificationResult.REPLACED,
    VerificationResult.INVALID,
}


def register(request):
    if request.method == "POST":
        form = RegistrationForm(request.POST)
        user = form.save() if form.is_valid() else None
        if user is not None:
            send_verification_email(request, user)
            # 註冊後自動登入，進到「請到信箱完成驗證」頁（PO 決定 Q75）。
            login(request, user)
            return redirect("accounts:verification_sent")
    else:
        form = RegistrationForm()
    return render(request, "accounts/register.html", {"form": form})


class LoginView(auth_views.LoginView):
    """登入。登入後回到登入前的頁面，沒有就回首頁（PO 決定 Q75）。

    登入前的頁面由網址的 next 帶入，沒有 next 時回到 `LOGIN_REDIRECT_URL`。
    已經登入的人打開登入頁時直接轉走，轉到同樣的頁面（PO 決定 Q80）。
    """

    form_class = LoginForm
    template_name = "accounts/login.html"
    redirect_authenticated_user = True

    def get_redirect_url(self, request=None):
        url = super().get_redirect_url(request)
        # next 是登入頁本身時不採用，否則已登入的人會一直轉回登入頁。
        if urlsplit(url).path == reverse("accounts:login"):
            return ""
        return url


class LogoutView(auth_views.LogoutView):
    """登出。只接受 POST，登出後回首頁，不顯示提示（PO 決定 Q80）。

    一律轉到 `LOGOUT_REDIRECT_URL`。Django 預設會先採用表單或網址帶的 next，
    這裡不採用，所以帶了 next 也不會轉到首頁以外的頁面。
    """

    def get_success_url(self):
        return self.get_default_redirect_url()


@login_required
def verification_sent(request):
    if request.user.email_verified:
        return redirect("catalog:home")
    return render(request, "accounts/verification_sent.html")


@require_POST
def resend_verification(request):
    if not request.user.is_authenticated:
        # 未登入時先登入，登入後回到可以重寄的頁面（PO 決定 Q74）。
        return redirect_to_login(reverse("accounts:verification_sent"))
    if request.user.email_verified:
        return redirect("catalog:home")
    # 重寄不限次數與間隔（PO 決定 Q78）。
    send_verification_email(request, request.user)
    messages.success(
        request, "已重新寄出驗證信。先前的連結已失效，新連結 24 小時內有效。"
    )
    return redirect("accounts:verification_sent")


@require_safe
def verify_email(request, token):
    if request.method == "HEAD":
        # 信箱或連結預覽服務可能先用 HEAD 檢查網址。這時用掉連結的話，
        # 使用者自己打開時會看到「已經使用過」，所以不驗證。
        return HttpResponse()
    result = EmailVerification.objects.verify(token)
    if (
        result in RESENDABLE_RESULTS
        and request.user.is_authenticated
        and request.user.email_verified
    ):
        # 已完成驗證的人打開失效的連結，不提供重寄，只說明 Email 已完成驗證（Q74）。
        result = VerificationResult.ALREADY_VERIFIED
    return render(
        request,
        "accounts/verify_email.html",
        {"result": result, "offers_resend": result in RESENDABLE_RESULTS},
    )


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def profile(request):
    notice = pop_notice(request, "profile")
    # Email 未驗證時不顯示表單，也不儲存（#13 驗收條件 1、2，Q97）。
    if not request.user.email_verified:
        return render(request, "accounts/profile.html", {"notice": notice})
    if request.method == "POST":
        form = ProfileForm(request.POST, user=request.user)
        if form.is_valid():
            form.save()
            # 儲存後留在本頁，顯示 toast（Sprint 5 設計稿 11）。
            messages.success(request, "已儲存個人檔案", extra_tags="profile")
            return redirect("accounts:profile")
    else:
        form = ProfileForm(user=request.user)
    return render(
        request,
        "accounts/profile.html",
        {"form": form, "notice": notice},
    )


@login_required
@require_POST
def request_deletion(request):
    submitted = User.objects.filter(
        pk=request.user.pk, is_deleted=False, deletion_request_id=None
    ).update(deletion_request_id=uuid4())
    if submitted:
        messages.success(request, "已送出刪除帳號申請", extra_tags="profile")
    return redirect("accounts:profile")


@login_required
@require_POST
def withdraw_deletion(request, request_id):
    withdrawn = User.objects.filter(
        pk=request.user.pk, is_deleted=False, deletion_request_id=request_id
    ).update(deletion_request_id=None)
    if withdrawn:
        messages.success(request, "已撤回刪除帳號申請", extra_tags="profile")
    return redirect("accounts:profile")
