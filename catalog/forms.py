import re
import warnings
from uuid import uuid4

from django import forms
from django.core.exceptions import ValidationError
from django.core.files.base import File
from PIL import Image, UnidentifiedImageError

from .models import CONDITION_GRADES, CONDITIONS, PAYMENT, SHIPPING, Category


def normalize_isbn(value):
    if not value:
        return None
    digits = re.sub(r"[\s-]", "", value).upper()
    if re.fullmatch(r"[0-9]{9}[0-9X]", digits):
        total = sum(
            (10 - i) * (10 if c == "X" else int(c)) for i, c in enumerate(digits)
        )
        if total % 11 == 0:
            return digits
    if re.fullmatch(r"97[89][0-9]{10}", digits):
        if sum(int(c) * (3 if i % 2 else 1) for i, c in enumerate(digits)) % 10 == 0:
            return digits
    raise ValidationError("ISBN 格式或檢查碼不正確，請修正或清空。")


def validate_image(upload):
    if upload.size > 5 * 1024 * 1024:
        raise ValidationError("超過 5 MB，請更換圖片。")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(upload, formats=["JPEG", "PNG", "WEBP"]) as image:
                ext = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp"}[image.format]
                image.verify()
            upload.seek(0)
            with Image.open(upload) as image:
                image.load()
    except (
        OSError,
        ValueError,
        SyntaxError,
        UnidentifiedImageError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ) as exc:
        raise ValidationError("請更換為可讀取的 JPEG、PNG 或 WebP 圖片。") from exc
    upload.seek(0)
    return File(upload, name=f"{uuid4().hex}.{ext}")


class MultipleFileInput(forms.FileInput):
    allow_multiple_selected = True


class PhotosField(forms.Field):
    widget = MultipleFileInput

    def clean(self, files):
        if not files or len(files) > 5:
            raise ValidationError("請選擇 1–5 張實拍照。")
        images = []
        errors = []
        for index, file in enumerate(files, 1):
            try:
                images.append(validate_image(file))
            except ValidationError as exc:
                errors.append(f"第 {index} 張：{exc.messages[0]}")
        if errors:
            raise ValidationError(errors)
        return images


class OrderedChoicesField(forms.MultipleChoiceField):
    def clean(self, value):
        selected = super().clean(value)
        return [key for key, _ in self.choices if key in selected]


class ConditionSelect(forms.RadioSelect):
    def create_option(self, name, value, *args, **kwargs):
        option = super().create_option(name, value, *args, **kwargs)
        option["description"] = CONDITION_GRADES[value][1]
        return option


class PublishForm(forms.Form):
    publish_id = forms.UUIDField(
        label="發布識別碼", initial=uuid4, widget=forms.HiddenInput
    )
    title = forms.CharField(label="書名", max_length=100)
    category = forms.ModelChoiceField(
        label="分類", queryset=Category.objects.order_by("pk"), empty_label="請選擇"
    )
    author = forms.CharField(label="作者", max_length=100, required=False)
    publisher = forms.CharField(label="出版社", max_length=50, required=False)
    edition = forms.CharField(
        label="版次",
        max_length=20,
        required=False,
        help_text="例如：初版、第 3 版、修訂版",
    )
    isbn = forms.CharField(
        label="ISBN", required=False, help_text="可填 10 碼或 13 碼，可含連字號"
    )
    cover = forms.FileField(
        label="封面圖",
        required=False,
        widget=forms.FileInput,
        help_text="JPEG、PNG 或 WebP，5 MB 以內。",
    )
    condition = forms.ChoiceField(
        label="書況", choices=CONDITIONS, widget=ConditionSelect
    )
    notes = forms.CharField(
        label="書況補充說明",
        max_length=200,
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="最多 200 字。寫出書況的細節，例如：第 3 章有幾頁螢光筆畫記。",
    )
    price = forms.RegexField(
        label="售價",
        regex=r"^[0-9]+\Z",
        help_text="新台幣整數，最低 50 元",
        widget=forms.TextInput(attrs={"inputmode": "numeric"}),
        error_messages={"invalid": "請填寫最低 50 元的新台幣整數。"},
    )
    photos = PhotosField(
        label="實拍照",
        help_text=(
            "1–5 張，JPEG、PNG 或 WebP，每張 5 MB 以內。"
            "第 1 張會顯示在首頁的刊登卡片上。"
        ),
    )
    shipping = OrderedChoicesField(
        label="物流方式", choices=SHIPPING, widget=forms.CheckboxSelectMultiple
    )
    payment = OrderedChoicesField(
        label="付款方式", choices=PAYMENT, widget=forms.CheckboxSelectMultiple
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            if name in ("shipping", "payment", "condition"):
                field.error_messages["required"] = f"請選擇{field.label}"
                continue
            field.widget.attrs["class"] = (
                "block min-h-11 w-full rounded-base border border-default-medium "
                "bg-neutral-primary px-3 py-2 focus:border-brand focus:ring-brand "
                "aria-invalid:border-danger"
            )
            field.error_messages["required"] = f"請填寫{field.label}"
            if name == "photos":
                field.widget.attrs["class"] = (
                    "absolute inset-0 w-full cursor-pointer opacity-0"
                )
            if name in ("photos", "cover"):
                field.widget.attrs["accept"] = "image/jpeg,image/png,image/webp"

    def clean_isbn(self):
        return normalize_isbn(self.cleaned_data["isbn"])

    def clean_cover(self):
        if len(self.files.getlist("cover")) > 1:
            raise ValidationError("請選擇一張封面圖。")
        cover = self.cleaned_data["cover"]
        return validate_image(cover) if cover else None

    def clean_price(self):
        digits = self.cleaned_data["price"].lstrip("0") or "0"
        # 先依位數排除過長輸入，再轉成資料庫可儲存的 64 位元整數。
        storage_max = 2**63 - 1
        if len(digits) > len(str(storage_max)) or int(digits) > storage_max:
            raise ValidationError("售價過高，超出可儲存的整數範圍。")
        price = int(digits)
        if price < 50:
            raise ValidationError("售價最低 50 元。")
        return price
