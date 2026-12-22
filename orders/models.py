from datetime import datetime, timedelta

from django.conf import settings
from django.db import models
from django.db.models import Q

from catalog.models import PAYMENT, SHIPPING, Listing


class Order(models.Model):
    class Status(models.TextChoices):
        PENDING_SHIPMENT = "待出貨", "待出貨"
        SHIPPING = "運送中", "運送中"
        AWAITING_RECEIPT = "待確認收貨", "待確認收貨"
        DISPUTED = "爭議處理中", "爭議處理中"
        COMPLETED = "訂單完成", "訂單完成"
        CANCELLED = "已取消", "已取消"

    class CancellationSource(models.TextChoices):
        BUYER = "買家", "買家"
        SELLER = "賣家", "賣家"
        SYSTEM = "系統", "系統"

    listing = models.ForeignKey(
        Listing, related_name="orders", on_delete=models.PROTECT
    )
    buyer = models.ForeignKey(
        settings.AUTH_USER_MODEL, related_name="purchases", on_delete=models.PROTECT
    )
    # 以下是下單當下的快照，之後改刊登或個人檔案都不影響這筆訂單（#21 驗收條件 3）。
    price = models.PositiveBigIntegerField("成交價")
    shipping = models.CharField("物流方式", max_length=8, choices=SHIPPING)
    payment = models.CharField("付款方式", max_length=10, choices=PAYMENT)
    recipient_name = models.CharField("收件人姓名", max_length=50)
    phone = models.CharField("手機號碼", max_length=10)
    pickup_store = models.CharField("取貨門市", max_length=50, blank=True)
    address = models.CharField("收件地址", max_length=200, blank=True)
    status = models.CharField(
        "訂單狀態",
        max_length=5,
        choices=Status.choices,
        default=Status.PENDING_SHIPMENT,
    )
    placed_at = models.DateTimeField("下單時間", auto_now_add=True)
    completed_at = models.DateTimeField("完成時間", null=True, blank=True)
    cancelled_by = models.CharField(
        "取消方", max_length=2, choices=CancellationSource.choices, blank=True
    )
    cancellation_reason = models.TextField("取消原因", blank=True)
    cancelled_at = models.DateTimeField("取消時間", null=True, blank=True)

    class Meta:
        verbose_name = "訂單"
        verbose_name_plural = "訂單"
        constraints = [
            # 同一筆刊登同時最多一筆進行中的訂單；取消後刊登可以再賣。
            models.UniqueConstraint(
                fields=["listing"],
                condition=~Q(status="已取消"),
                name="one_active_order_per_listing",
            )
        ]

    def __str__(self) -> str:
        return f"訂單 {self.pk}：{self.listing}"

    @property
    def seller(self):
        # 賣家由刊登推導，不另存一份（Wiki「設計審查」第 7 條 A 案）。
        return self.listing.seller


class Review(models.Model):
    order = models.ForeignKey(Order, related_name="reviews", on_delete=models.PROTECT)
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL, related_name="reviews_given", on_delete=models.PROTECT
    )
    reviewee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        related_name="reviews_received",
        on_delete=models.PROTECT,
    )
    stars = models.PositiveSmallIntegerField("星等")
    comment = models.CharField("留言", max_length=200, blank=True)
    created_at = models.DateTimeField("建立時間", auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["order", "reviewer"], name="one_review_per_order_reviewer"
            ),
            models.CheckConstraint(
                condition=Q(stars__range=(1, 5)), name="review_stars_1_to_5"
            ),
        ]

    def __str__(self):
        return f"訂單 {self.order_id}：{self.stars} 顆星"


class Shipment(models.Model):
    class Status(models.TextChoices):
        SHIPPED = "已出貨", "已出貨"
        IN_TRANSIT = "配送中", "配送中"
        PICKED_UP = "已取貨", "已取貨"

    order = models.OneToOneField(
        Order, related_name="shipment", on_delete=models.PROTECT
    )
    shipping = models.CharField("物流方式", max_length=8, choices=SHIPPING)
    tracking_number = models.CharField("託運單號", max_length=20, unique=True)
    status = models.CharField(
        "物流狀態", max_length=3, choices=Status.choices, default=Status.SHIPPED
    )
    shipped_at = models.DateTimeField("出貨時間")
    picked_up_at = models.DateTimeField("取貨時間", null=True, blank=True)

    class Meta:
        verbose_name = "模擬物流"
        verbose_name_plural = "模擬物流"

    def __str__(self) -> str:
        return self.tracking_number

    @property
    def next_status(self) -> Status | None:
        if self.order.status != Order.Status.SHIPPING or self.picked_up_at is not None:
            return None
        if self.status == self.Status.SHIPPED:
            return self.Status.IN_TRANSIT
        if self.status == self.Status.IN_TRANSIT:
            return self.Status.PICKED_UP
        return None

    @property
    def receipt_deadline(self) -> datetime | None:
        if self.picked_up_at is None:
            return None
        return self.picked_up_at + timedelta(hours=settings.RECEIPT_CONFIRMATION_HOURS)


class Dispute(models.Model):
    class Ruling(models.TextChoices):
        SELLER = "賣家有理", "賣家有理"
        BUYER = "買家有理", "買家有理"

    order = models.OneToOneField(
        Order, related_name="dispute", on_delete=models.PROTECT
    )
    reason = models.CharField("爭議原因", max_length=200)
    seller_response = models.CharField("賣家回應", max_length=200, blank=True)
    created_at = models.DateTimeField("開案時間", auto_now_add=True)
    responded_at = models.DateTimeField("賣家回應時間", null=True, blank=True)
    ruling = models.CharField(
        "裁決結果", max_length=4, choices=Ruling.choices, blank=True
    )
    ruling_reason = models.CharField("裁決理由", max_length=200, blank=True)
    ruled_at = models.DateTimeField("裁決時間", null=True, blank=True)

    class Meta:
        verbose_name = "書況爭議"
        verbose_name_plural = "書況爭議"

    def __str__(self):
        return f"訂單 {self.order_id} 的書況爭議"


class DisputePhoto(models.Model):
    dispute = models.ForeignKey(
        Dispute, related_name="photos", on_delete=models.CASCADE
    )
    image = models.ImageField("書況照片", upload_to="disputes/")

    class Meta:
        ordering = ["pk"]

    def __str__(self):
        return f"書況爭議 {self.dispute_id} 的照片 {self.pk}"
