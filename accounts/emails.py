from django.core.mail import EmailMessage
from django.template.loader import render_to_string
from django.urls import reverse

from .models import EmailVerification, User


def send_verification_email(request, user: User) -> None:
    """寄出新的 Email 驗證連結，使用者先前收到的連結會立即失效。

    開發與驗收用 console backend，信件內容印在終端機，不實際寄出（PO 決定 Q69）。
    信件每一行都不超過 78 bytes 時，Python 會用 8bit 編碼，終端機印出的是看得懂的文字；
    超過時會改用 base64，看不出連結。所以信件不放暱稱這類長度不固定的內容。
    """
    token = EmailVerification.objects.issue(user)
    verify_url = request.build_absolute_uri(
        reverse("accounts:verify_email", args=[token])
    )
    body = render_to_string(
        "accounts/email/verification.txt", {"verify_url": verify_url}
    )
    EmailMessage("二手書交易平台 Email 驗證", body, to=[user.email]).send()
