from django.conf import settings
from django.db import models
from django.db.models.functions import Lower

CONDITION_GRADES = {
    "5": ("全新", "未使用，封面、書背和內頁完整，無畫記、折痕或污漬。"),
    "4": ("幾乎全新", "翻閱過但看不出明顯使用痕跡，內頁無畫記，書角可有極輕微磨痕。"),
    "3": (
        "狀況良好",
        "可有輕微泛黃、少量折角或零星畫記。頁面完整，文字清楚，裝訂牢固。",
    ),
    "2": (
        "使用痕跡明顯",
        "有多處畫記、折痕、泛黃或封面磨損。頁面仍完整，內容可正常閱讀。",
    ),
    "1": (
        "書況有缺損",
        "有缺頁、脫頁、裝訂鬆脫，或有撕裂、水漬、污漬等影響閱讀的損傷。",
    ),
}
CONDITIONS = [(value, name) for value, (name, _) in CONDITION_GRADES.items()]
SHIPPING = [("pickup", "超商取貨"), ("delivery", "宅配")]
PAYMENT = [("bank", "銀行轉帳"), ("electronic", "電子支付轉帳")]


class Category(models.Model):
    name = models.CharField("分類名稱", max_length=100)

    class Meta:
        verbose_name = "書籍分類"
        verbose_name_plural = "書籍分類"
        constraints = [
            # 英文大小寫不同也算同名（Q105），例如 Comics 與 comics。
            models.UniqueConstraint(
                Lower("name"),
                name="category_name_case_insensitive_unique",
                violation_error_message="已經有同名的分類，英文大小寫不同也算同名。",
            ),
        ]

    def __str__(self):
        return self.name


class Book(models.Model):
    title = models.CharField(max_length=100)
    category = models.ForeignKey(Category, on_delete=models.PROTECT)
    author = models.CharField(max_length=100, blank=True)
    publisher = models.CharField(max_length=50, blank=True)
    edition = models.CharField(max_length=20, blank=True)
    isbn = models.CharField(max_length=13, unique=True, null=True, blank=True)
    cover = models.ImageField(upload_to="covers/", blank=True)

    def __str__(self):
        return self.title


class Listing(models.Model):
    # 公開查詢與保留庫存都須檢查下架限制與賣家資格（Q44、Q45）。
    PUBLIC = models.Q(
        status="上架中",
        admin_restricted=False,
        seller__is_suspended=False,
        seller__deletion_request_id=None,
        seller__is_deleted=False,
    )

    publish_id = models.UUIDField()
    seller = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    book = models.ForeignKey(Book, on_delete=models.PROTECT)
    condition = models.CharField(max_length=1, choices=CONDITIONS)
    notes = models.CharField(max_length=200, blank=True)
    price = models.PositiveBigIntegerField()
    shipping = models.JSONField()
    payment = models.JSONField()
    status = models.CharField(
        "狀態",
        max_length=3,
        choices=[(s, s) for s in ("上架中", "交易中", "已售出", "已下架")],
        default="上架中",
    )
    admin_restricted = models.BooleanField(
        "管理員下架限制", default=False, editable=False
    )
    admin_removal_reason = models.TextField(
        "最近一次管理員下架原因", blank=True, editable=False
    )
    published_at = models.DateTimeField(auto_now_add=True)
    # 書況、照片或交易條件變動後，不能用編輯前的資料成立訂單。
    revision = models.PositiveBigIntegerField(default=0, editable=False)

    class Meta:
        verbose_name = "刊登"
        verbose_name_plural = "刊登"
        constraints = [
            models.UniqueConstraint(
                fields=["seller", "publish_id"], name="unique_seller_publish_id"
            )
        ]

    def __str__(self):
        return self.book.title

    def shipping_options(self) -> list[tuple[str, str]]:
        """賣家為這筆刊登設定的物流方式，依固定順序回傳（代碼, 名稱）。"""
        return [option for option in SHIPPING if option[0] in self.shipping]

    def payment_options(self) -> list[tuple[str, str]]:
        """賣家為這筆刊登設定的付款方式，依固定順序回傳（代碼, 名稱）。"""
        return [option for option in PAYMENT if option[0] in self.payment]

    def can_edit(self) -> bool:
        return self.status in ("上架中", "已下架")

    def reserve(self) -> bool:
        """把「上架中」的刊登改成「交易中」，回傳有沒有改成功。

        用條件更新，同時有兩筆下單時只有一筆會成功（#21 驗收條件 4）。
        要和建立訂單放在同一個 transaction，由訂單模組呼叫。
        """
        reserved = Listing.objects.filter(
            self.PUBLIC, pk=self.pk, revision=self.revision
        ).update(status="交易中")
        if reserved:
            self.status = "交易中"
        return bool(reserved)


class ListingPhoto(models.Model):
    listing = models.ForeignKey(
        Listing, related_name="photos", on_delete=models.CASCADE
    )
    position = models.PositiveSmallIntegerField()
    image = models.ImageField(upload_to="photos/")

    class Meta:
        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(
                fields=["listing", "position"], name="unique_listing_photo_position"
            )
        ]

    def __str__(self):
        return f"{self.listing} 第 {self.position} 張"
