from django import forms
from django.core.validators import RegexValidator

from catalog.forms import PhotosField

from .models import Dispute

PHONE_ERROR = "手機號碼要是 09 開頭的 10 碼數字"

# 物流方式需要的收件欄位（F1）。沒選到的欄位清空，不保存（#21 跨 Story 品質要求）。
SHIPPING_FIELDS = {"pickup": "pickup_store", "delivery": "address"}


class CancelOrderForm(forms.Form):
    reason = forms.CharField(
        label="取消原因", max_length=200, error_messages={"required": "請填寫取消原因"}
    )


class ReviewForm(forms.Form):
    stars = forms.TypedChoiceField(
        label="星等",
        choices=[(n, f"{n} 顆星") for n in range(1, 6)],
        coerce=int,
        widget=forms.RadioSelect,
        error_messages={
            "required": "請選擇星等",
            "invalid_choice": "請選擇 1 到 5 顆星",
        },
    )
    comment = forms.CharField(
        label="留言（選填）",
        max_length=200,
        required=False,
        error_messages={"max_length": "留言最多 200 字"},
    )


class OrderForm(forms.Form):
    shipping = forms.ChoiceField(
        label="物流方式",
        widget=forms.RadioSelect,
        error_messages={
            "required": "請選擇物流方式",
            "invalid_choice": "請從賣家提供的物流方式選一種",
        },
    )
    recipient_name = forms.CharField(
        label="收件人姓名",
        max_length=50,
        error_messages={"required": "請填寫收件人姓名"},
    )
    # 含連字號或空白時不自動去掉，視為格式不符（Q94），所以不 strip。
    phone = forms.CharField(
        label="手機號碼",
        strip=False,
        validators=[RegexValidator(r"\A09\d{8}\Z", PHONE_ERROR)],
        error_messages={"required": "請填寫手機號碼"},
    )
    pickup_store = forms.CharField(label="取貨門市", max_length=50, required=False)
    address = forms.CharField(label="收件地址", max_length=200, required=False)
    payment = forms.ChoiceField(
        label="付款方式",
        widget=forms.RadioSelect,
        error_messages={
            "required": "請選擇付款方式",
            "invalid_choice": "請從賣家提供的付款方式選一種",
        },
    )

    def __init__(self, *args, listing, **kwargs):
        super().__init__(*args, **kwargs)
        for name, options in (
            ("shipping", listing.shipping_options()),
            ("payment", listing.payment_options()),
        ):
            self.fields[name].choices = options
            # 賣家只提供一種時預先選好（Sprint 5 設計稿 08）。
            if len(options) == 1:
                self.fields[name].initial = options[0][0]

    def clean(self):
        cleaned = super().clean()
        selected = SHIPPING_FIELDS.get(cleaned.get("shipping"))
        for name in SHIPPING_FIELDS.values():
            if name != selected:
                cleaned[name] = ""
                self.errors.pop(name, None)
            elif not cleaned.get(name) and name not in self.errors:
                self.add_error(name, f"請填寫{self.fields[name].label}")
        return cleaned


class DisputeForm(forms.Form):
    reason = forms.CharField(
        label="爭議原因", max_length=200, error_messages={"required": "請填寫爭議原因"}
    )
    photos = PhotosField(label="書況實拍照")


class DisputeResponseForm(forms.Form):
    response = forms.CharField(
        label="賣家回應", max_length=200, error_messages={"required": "請填寫賣家回應"}
    )


class DisputeRulingForm(forms.Form):
    ruling = forms.ChoiceField(
        label="裁決結果",
        choices=Dispute.Ruling.choices,
        widget=forms.RadioSelect,
        error_messages={
            "required": "請選擇裁決結果。",
            "invalid_choice": "請選擇賣家有理或買家有理。",
        },
    )
    reason = forms.CharField(
        label="裁決理由",
        max_length=200,
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="最多 200 字。買賣雙方會在訂單詳情看到裁決結果與理由。",
        error_messages={
            "required": "請填寫裁決理由。",
            "max_length": "裁決理由最多 200 字。",
        },
    )
