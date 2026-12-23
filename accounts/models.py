import hashlib
import secrets
from datetime import timedelta
from enum import StrEnum

from django.conf import settings
from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.db import models, transaction
from django.db.models.functions import Lower
from django.utils import timezone


class UserManager(BaseUserManager):
    use_in_migrations = True

    def eligible_sellers(self):
        """供條件式更新在寫入當下檢查 can_sell() 的資格。"""
        return self.filter(
            email_verified=True,
            is_suspended=False,
            deletion_request_id=None,
            is_deleted=False,
        )

    @classmethod
    def normalize_email(cls, email: str | None) -> str:
        # Email 比對不分大小寫（PO 決定 Q70），整個 Email 轉成小寫後再存入或查詢。
        return super().normalize_email(email).lower()

    def get_by_natural_key(self, username: str | None) -> "User":
        return super().get_by_natural_key(self.normalize_email(username))

    async def aget_by_natural_key(self, username: str | None) -> "User":
        # 非同步登入（aauthenticate）用這個方法查帳號，Email 也要先轉小寫。
        return await super().aget_by_natural_key(self.normalize_email(username))

    def _create_user(self, email: str, password: str | None, **extra_fields) -> "User":
        if not email:
            raise ValueError("必須提供 Email")
        user = self.model(email=self.normalize_email(email), **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(
        self, email: str, password: str | None = None, **extra_fields
    ) -> "User":
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(
        self, email: str, password: str | None = None, **extra_fields
    ) -> "User":
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        if extra_fields["is_staff"] is not True:
            raise ValueError("超級使用者的 is_staff 必須為 True")
        if extra_fields["is_superuser"] is not True:
            raise ValueError("超級使用者的 is_superuser 必須為 True")
        return self._create_user(email, password, **extra_fields)


class User(AbstractUser):
    username = None
    email = models.EmailField("Email", unique=True)
    nickname = models.CharField("暱稱", max_length=20)
    # 不能用 is_active 表示：未驗證的帳號也要能登入（#12 驗收條件 1）。
    email_verified = models.BooleanField("Email 已驗證", default=False)
    is_suspended = models.BooleanField("停權", default=False, editable=False)
    # 撤回後再申請會拿到新編號，避免舊的確認頁處理到新申請。
    deletion_request_id = models.UUIDField("刪除申請編號", null=True, editable=False)
    is_deleted = models.BooleanField("已刪除", default=False, editable=False)
    # 刪除後 email 換成不會重複的值，原 Email 保留在這裡（Q106）。
    deleted_email = models.EmailField("刪除前的 Email", blank=True, editable=False)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    objects = UserManager()

    class Meta(AbstractUser.Meta):
        constraints = [
            # Email 存入前都會轉成小寫（Q70）。沒經過 UserManager 直接寫入時，
            # 由資料庫擋下只差大小寫的重複 Email。
            models.UniqueConstraint(
                Lower("email"),
                name="user_email_case_insensitive_unique",
                violation_error_message="這個 Email 已經註冊過",
            ),
        ]

    def __str__(self) -> str:
        return self.display_name if self.is_deleted else self.email

    @property
    def display_name(self) -> str:
        return "已刪除的使用者" if self.is_deleted else self.nickname

    def can_trade(self) -> bool:
        """停權與刪除申請限制新交易，既有訂單照常處理；停權期間另外不能評價（Q125）。"""
        return (
            self.email_verified
            and not self.is_suspended
            and not self.deletion_request_id
            and not self.is_deleted
        )

    def can_sell(self) -> bool:
        """回傳帳號能否發布新刊登或重新上架。

        其他模組透過這個方法判斷賣家資格，不直接讀帳號欄位。
        資格變更時，須同步檢查 UserManager.eligible_sellers() 與 Listing.PUBLIC。
        管理員下架限制只適用於個別刊登，由 Listing.PUBLIC 與重新上架時另行檢查。
        """
        return self.can_trade()

    def can_buy(self) -> bool:
        """回傳帳號能否下單。

        其他模組透過這個方法判斷買家資格，不直接讀帳號欄位。
        """
        return self.can_trade()

    def is_admin(self) -> bool:
        """回傳這個帳號是不是管理員。

        MVP 只有一種管理員角色（Q24），對應 Django 的超級使用者，由團隊用
        `createsuperuser` 建立。只勾 is_staff 的帳號只有部分權限，不算管理員。
        其他模組要判斷管理員身分時呼叫這個方法，不要直接讀 is_staff 或 is_superuser。
        這個方法不包含啟用狀態，呼叫的地方要自己檢查 is_active。
        """
        return self.is_staff and self.is_superuser


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class VerificationResult(StrEnum):
    VERIFIED = "verified"
    USED = "used"
    ALREADY_VERIFIED = "already_verified"
    EXPIRED = "expired"
    REPLACED = "replaced"
    INVALID = "invalid"


class EmailVerificationManager(models.Manager):
    def issue(self, user: User) -> str:
        """讓使用者先前寄出的連結失效，建立新連結，回傳放在網址裡的 token。"""
        now = timezone.now()
        token = secrets.token_urlsafe(16)
        with transaction.atomic():
            self.filter(
                user=user, used_at__isnull=True, replaced_at__isnull=True
            ).update(replaced_at=now)
            self.create(user=user, token_hash=hash_token(token), sent_at=now)
        return token

    def verify(self, token: str) -> VerificationResult:
        """用驗證連結裡的 token 驗證 Email，回傳結果。"""
        verification = (
            self.select_related("user").filter(token_hash=hash_token(token)).first()
        )
        if verification is None or verification.user.is_deleted:
            return VerificationResult.INVALID
        if verification.used_at is not None:
            return VerificationResult.USED
        if verification.user.email_verified:
            return VerificationResult.ALREADY_VERIFIED
        if verification.replaced_at is not None:
            return VerificationResult.REPLACED
        now = timezone.now()
        if now >= verification.sent_at + EmailVerification.VALID_FOR:
            return VerificationResult.EXPIRED

        with transaction.atomic():
            # SQLite 會忽略 select_for_update()，改用有條件的更新，
            # 確保同時開啟同一個連結或剛好重寄時，連結只會成功使用一次。
            claimed = self.filter(
                pk=verification.pk,
                user__is_deleted=False,
                used_at__isnull=True,
                replaced_at__isnull=True,
            ).update(used_at=now)
            if not claimed:
                return self.verify(token)
            User.objects.filter(pk=verification.user_id, is_deleted=False).update(
                email_verified=True
            )
        return VerificationResult.VERIFIED


class EmailVerification(models.Model):
    """寄給使用者的 Email 驗證連結。

    連結寄出起 24 小時內有效，只能成功使用一次，重寄後先前的連結立即失效
    （PO 決定 Q53）。Django 內建的 token 不記錄狀態，做不到後兩項，
    所以每次寄出都存一筆。資料庫只存 token 的雜湊值，資料外洩時無法直接拿來驗證。
    """

    VALID_FOR = timedelta(hours=24)

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="email_verifications",
        verbose_name="使用者",
    )
    token_hash = models.CharField("token 雜湊值", max_length=64, unique=True)
    sent_at = models.DateTimeField("寄出時間")
    used_at = models.DateTimeField("使用時間", null=True, blank=True)
    replaced_at = models.DateTimeField("被新連結取代的時間", null=True, blank=True)

    objects = EmailVerificationManager()

    class Meta:
        verbose_name = "Email 驗證連結"
        verbose_name_plural = "Email 驗證連結"

    def __str__(self) -> str:
        return f"{self.user}（{timezone.localtime(self.sent_at):%Y-%m-%d %H:%M} 寄出）"


class RecipientInfo(models.Model):
    """使用者存在個人檔案的收件資訊，下單時帶入所選物流方式需要的欄位。

    四項都選填（Q15、F1），格式由個人檔案的表單檢查（Q55、Q94）。
    依 PO 決定拆成獨立的 model，不放在 User 上（設計審查第 6 條）。
    訂單另存當次的收件資訊，這裡修改不影響已成立的訂單。
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="recipient_info",
        verbose_name="使用者",
    )
    recipient_name = models.CharField("收件人姓名", max_length=50, blank=True)
    phone = models.CharField("手機號碼", max_length=10, blank=True)
    pickup_store = models.CharField("取貨門市", max_length=50, blank=True)
    address = models.CharField("收件地址", max_length=200, blank=True)

    class Meta:
        verbose_name = "收件資訊"
        verbose_name_plural = "收件資訊"

    def __str__(self) -> str:
        return f"{self.user} 的收件資訊"
