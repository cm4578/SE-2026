from django import forms
from django.contrib.auth import authenticate, password_validation
from django.contrib.auth.forms import BaseUserCreationForm, UserChangeForm
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import IntegrityError, transaction
from django.views.decorators.debug import sensitive_variables

from .models import RecipientInfo, User

PHONE_ERROR = "手機號碼要是 09 開頭的 10 碼數字"


def nickname_field() -> forms.CharField:
    # 暱稱去除頭尾空白後須為 1–20 個字元，可以重複（PO 決定 Q55）。
    return forms.CharField(
        label="暱稱",
        max_length=User._meta.get_field("nickname").max_length,
        error_messages={"required": "請填寫暱稱"},
    )


class UserAdminCreationForm(BaseUserCreationForm):
    class Meta:
        model = User
        fields = ["email"]


class UserAdminChangeForm(UserChangeForm):
    class Meta:
        model = User
        fields = "__all__"


class RegistrationForm(forms.Form):
    EMAIL_TAKEN = "這個 Email 已經註冊過"
    # 對應 config/settings.py 的 AUTH_PASSWORD_VALIDATORS，設定改了這裡也要跟著改。
    PASSWORD_RULES = [
        "至少 8 個字元",
        "不能全是數字",
        "不能是常見的密碼",
        "不能和你的 Email 太像",
    ]
    PASSWORD_ERRORS = {
        "password_too_short": "密碼太短，請輸入至少 8 個字元",
        "password_entirely_numeric": "密碼不能全是數字，請加入英文字母或符號",
        "password_too_common": "這個密碼太常見，請換一個不容易被猜到的密碼",
        "password_too_similar": "密碼和你的 Email 太像，請換一個密碼",
    }
    PASSWORD_MISMATCH = "兩次輸入的密碼不一樣，請再輸入一次"

    email = forms.EmailField(
        label="Email",
        max_length=User._meta.get_field("email").max_length,
        error_messages={"required": "請填寫 Email"},
    )
    password = forms.CharField(
        label="密碼",
        strip=False,
        error_messages={"required": "請填寫密碼"},
    )
    password_confirm = forms.CharField(
        label="確認密碼",
        strip=False,
        error_messages={"required": "請填寫確認密碼"},
    )
    nickname = nickname_field()

    def __init__(self, *args, **kwargs):
        # 欄位 id 和設計稿一致，例如 email、password、nickname。
        kwargs.setdefault("auto_id", "%s")
        super().__init__(*args, **kwargs)

    def clean_email(self) -> str:
        email = User.objects.normalize_email(self.cleaned_data["email"])
        if User.objects.filter(email=email).exists():
            raise ValidationError(self.EMAIL_TAKEN, code="email_taken")
        return email

    def clean(self):
        cleaned_data = super().clean()
        password = cleaned_data.get("password")
        if password:
            user = User(
                email=cleaned_data.get("email", ""),
                nickname=cleaned_data.get("nickname", ""),
            )
            try:
                password_validation.validate_password(password, user)
            except ValidationError as error:
                # 錯誤訊息改用設計稿的寫法：說明哪條規則沒過、要怎麼改。
                for item in error.error_list:
                    message = self.PASSWORD_ERRORS.get(item.code, item)
                    self.add_error("password", message)
        password_confirm = cleaned_data.get("password_confirm")
        if password and password_confirm and password != password_confirm:
            self.add_error("password_confirm", self.PASSWORD_MISMATCH)
        return cleaned_data

    def save(self) -> User | None:
        """建立 Email 尚未驗證的一般使用者帳號。

        同時有兩個人用同一個 Email 註冊時，資料庫的唯一限制會擋下後到的那一筆，
        這時在 Email 欄位加上錯誤並回傳 None。
        """
        try:
            with transaction.atomic():
                return User.objects.create_user(
                    email=self.cleaned_data["email"],
                    password=self.cleaned_data["password"],
                    nickname=self.cleaned_data["nickname"],
                )
        except IntegrityError:
            self.add_error(
                "email", ValidationError(self.EMAIL_TAKEN, code="email_taken")
            )
            return None


class LoginForm(forms.Form):
    """登入表單（設計稿 07 登入）。

    用法和 Django 的 `AuthenticationForm` 相同，`LoginView` 可以直接使用。
    欄位名稱改成 email，和設計稿、註冊表單一致。
    """

    INVALID_LOGIN = "Email 或密碼不正確"

    # 不檢查 Email 格式：格式不對的 Email 一定登入不了，一律顯示 INVALID_LOGIN。
    email = forms.CharField(
        label="Email",
        error_messages={"required": "請填寫 Email"},
    )
    password = forms.CharField(
        label="密碼",
        strip=False,
        error_messages={"required": "請填寫密碼"},
    )

    def __init__(self, request=None, *args, **kwargs):
        self.request = request
        self.user_cache = None
        # 欄位 id 和設計稿一致：email、password。
        kwargs.setdefault("auto_id", "%s")
        super().__init__(*args, **kwargs)

    @sensitive_variables()
    def clean(self):
        email = self.cleaned_data.get("email")
        password = self.cleaned_data.get("password")
        if email and password:
            # Email 尚未驗證也能登入（PO 決定 Q54），所以驗證狀態不影響登入。
            # Email 比對不分大小寫（Q70），由 UserManager.get_by_natural_key 處理。
            self.user_cache = authenticate(self.request, email=email, password=password)
            if self.user_cache is None:
                # Email 沒註冊和密碼錯都顯示同一句，照設計稿 07 登入的錯誤狀態。
                raise ValidationError(self.INVALID_LOGIN, code="invalid_login")
        return self.cleaned_data

    def get_user(self) -> User | None:
        return self.user_cache


class ProfileForm(forms.Form):
    """個人檔案（Sprint 5 設計稿 11）：暱稱和選填的收件資訊（#13）。"""

    RECIPIENT_FIELDS = ("recipient_name", "phone", "pickup_store", "address")

    nickname = nickname_field()
    # 收件資訊都選填，姓名、門市、地址去除頭尾空白後為空視為未填（Q55）。
    recipient_name = forms.CharField(label="收件人姓名", max_length=50, required=False)
    # 含連字號或空白時不自動去掉，視為格式不符（Q94），所以不 strip。
    phone = forms.CharField(
        label="手機號碼",
        strip=False,
        required=False,
        validators=[RegexValidator(r"\A09\d{8}\Z", PHONE_ERROR)],
    )
    pickup_store = forms.CharField(label="取貨門市", max_length=50, required=False)
    address = forms.CharField(label="收件地址", max_length=200, required=False)

    def __init__(self, *args, user: User, **kwargs):
        self.user = user
        info = RecipientInfo.objects.filter(user=user).first()
        kwargs.setdefault(
            "initial",
            {
                "nickname": user.nickname,
                **{name: getattr(info, name, "") for name in self.RECIPIENT_FIELDS},
            },
        )
        kwargs.setdefault("auto_id", "%s")
        super().__init__(*args, **kwargs)

    def save(self) -> None:
        with transaction.atomic():
            User.objects.filter(pk=self.user.pk).update(
                nickname=self.cleaned_data["nickname"]
            )
            RecipientInfo.objects.update_or_create(
                user=self.user,
                defaults={
                    name: self.cleaned_data[name] for name in self.RECIPIENT_FIELDS
                },
            )
