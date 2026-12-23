import re
import zlib
from io import BytesIO
from uuid import uuid4

from django import forms
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from PIL import Image

from .models import CONDITION_GRADES, CONDITIONS, PAYMENT, SHIPPING, Book, Category


class PriceField(forms.RegexField):
    default_error_messages = {"invalid": "請填寫 0 或正整數，限用半形數字。"}

    def __init__(self, **kwargs):
        super().__init__(regex=r"^[0-9]+\Z", **kwargs)

    def clean(self, value):
        value = super().clean(value)
        if not value:
            return None
        digits = value.lstrip("0") or "0"
        # 先依位數排除過長輸入，再轉成資料庫可儲存的 64 位元整數。
        storage_max = 2**63 - 1
        if len(digits) > len(str(storage_max)) or int(digits) > storage_max:
            raise ValidationError(f"{self.label}過高，超出可儲存的整數範圍。")
        return int(digits)


class ListingSearchForm(forms.Form):
    q = forms.CharField(label="書名、作者或 ISBN", required=False)
    category = forms.ModelChoiceField(
        label="分類",
        queryset=Category.objects.order_by("pk"),
        required=False,
        empty_label="全部分類",
        error_messages={"invalid_choice": "請選擇清單中的分類。"},
    )
    min_price = PriceField(label="最低價", required=False)
    max_price = PriceField(label="最高價", required=False)

    def clean(self):
        data = super().clean()
        minimum = data.get("min_price")
        maximum = data.get("max_price")
        if minimum is not None and maximum is not None and minimum > maximum:
            self.add_error("max_price", "最高價不能低於最低價。")
            del data["min_price"]
        return data


def isbn_digits(value):
    return re.sub(r"[\s-]", "", value).upper()


def normalize_isbn(value):
    if not value:
        return None
    digits = isbn_digits(value)
    if re.fullmatch(r"[0-9]{9}[0-9X]", digits):
        total = sum(
            (10 - i) * (10 if c == "X" else int(c)) for i, c in enumerate(digits)
        )
        if total % 11 == 0:
            return digits
    if re.fullmatch(r"97[89][0-9]{10}", digits):
        if sum(int(c) * (3 if i % 2 else 1) for i, c in enumerate(digits)) % 10 == 0:
            return digits
    raise ValidationError("ISBN 格式或檢查碼不正確，請修正或清空")


MAX_IMAGE_BYTES = 5 * 1024 * 1024
# 手機預設拍照最高約 2,450 萬像素（iPhone 的 5712×4284），上限留一點餘裕。
MAX_IMAGE_PIXELS = 25_000_000
ORIENTATION = 0x0112
UNREADABLE_IMAGE = "請更換為可讀取的 JPEG、PNG 或 WebP 圖片。"
TOO_MANY_PIXELS = "尺寸超過 2,500 萬像素，請縮小或更換圖片。"


def read_orientation(payload):
    # 直接讀 EXIF，不解碼影像。EXIF 壞掉就當作沒有方向。
    exif = Image.Exif()
    try:
        exif.load(payload)
        return exif.get(ORIENTATION)
    except Exception:
        return None


def orientation_exif(orientation):
    """只含拍攝方向的 EXIF，去掉其他資料後直拍照片仍照原方向顯示。"""
    if orientation not in range(2, 9):
        return b""
    exif = Image.Exif()
    exif[ORIENTATION] = orientation
    return exif.tobytes()


# 掃描壓縮資料時略過跳脫位元組、RST 與標記前的 FF 填充。
JPEG_MARKER = re.compile(rb"\xff[^\x00\xd0-\xd7\xff]")
JPEG_KEPT_APPS = {0xE2: b"ICC_PROFILE\x00", 0xEE: b"Adobe"}


def strip_jpeg(data, orientation):
    """去掉 EXIF、XMP、IPTC、註解與 MPF，只留第一張影像。"""
    exif = orientation_exif(orientation)
    out = [b"\xff\xd8"]
    pos = 2
    while True:
        if data[pos] != 0xFF:
            raise ValueError("JPEG 標記格式錯誤")
        marker = data[pos + 1]
        if marker == 0xFF:
            pos += 1
            continue
        if marker == 0xD9:
            out.append(b"\xff\xd9")
            return b"".join(out)
        if exif and marker != 0xE0:
            out.append(b"\xff\xe1" + (len(exif) + 2).to_bytes(2, "big") + exif)
            exif = b""
        if marker == 0x01 or 0xD0 <= marker <= 0xD7:
            out.append(data[pos : pos + 2])
            pos += 2
            continue
        length = int.from_bytes(data[pos + 2 : pos + 4], "big")
        if length < 2:
            raise ValueError("JPEG 區段長度錯誤")
        end = pos + 2 + length
        if marker == 0xDA:
            found = JPEG_MARKER.search(data, end)
            if found is None:
                raise ValueError("JPEG 影像資料不完整")
            end = found.start()
            out.append(data[pos:end])
        elif marker == 0xE0:
            header = data[pos + 4 : min(pos + 18, end)]
            if len(header) == 14 and header.startswith(b"JFIF\x00"):
                # 保留版本、單位與密度，將縮圖寬高歸零並丟棄縮圖資料。
                out.append(b"\xff\xe0\x00\x10" + header[:12] + b"\x00\x00")
        elif 0xE1 <= marker <= 0xEF or marker == 0xFE:
            prefix = JPEG_KEPT_APPS.get(marker)
            if prefix and data[pos + 4 : end].startswith(prefix):
                out.append(data[pos:end])
        else:
            out.append(data[pos:end])
        pos = end


def png_chunk(kind, payload):
    body = kind + payload
    return len(payload).to_bytes(4, "big") + body + zlib.crc32(body).to_bytes(4, "big")


# 只留影像與色彩需要的區塊；eXIf、文字（含 XMP）、時間戳記與私有區塊都丟掉。
PNG_KEPT_CHUNKS = set(
    b"IHDR PLTE IDAT IEND tRNS cHRM gAMA iCCP sBIT sRGB cICP mDCV cLLI bKGD pHYs"
    b" acTL fcTL fdAT".split()
)


# 影像資料開始後只會有影像資料、動畫影格與 IEND，其他區塊放錯位置會讓 Pillow 讀錯。
PNG_AFTER_IDAT = {b"IDAT", b"fcTL", b"fdAT", b"IEND"}


def strip_png(data, orientation):
    out = [data[:8]]
    first_idat = None
    pos = 8
    kept = PNG_KEPT_CHUNKS
    while True:
        kind = data[pos + 4 : pos + 8]
        end = pos + 12 + int.from_bytes(data[pos : pos + 4], "big")
        if end > len(data):
            raise ValueError("PNG 區塊不完整")
        if kind == b"eXIf" and orientation is None:
            value = read_orientation(data[pos + 8 : end - 4])
            if value in range(1, 9):
                orientation = value
        if kind == b"IDAT" and first_idat is None:
            first_idat = len(out)
            kept = PNG_AFTER_IDAT
        if kind in kept:
            out.append(data[pos:end])
        if kind == b"IEND":
            # eXIf 可在 IDAT 後，讀完所有區塊才把最小 EXIF 放到影像前。
            exif = orientation_exif(orientation)[6:]
            if exif and first_idat is not None:
                out.insert(first_idat, png_chunk(b"eXIf", exif))
            return b"".join(out)
        pos = end


# 只留影像與色彩需要的區塊；EXIF、XMP 與私有區塊都丟掉。
WEBP_KEPT_CHUNKS = {b"VP8X", b"ICCP", b"ANIM", b"ANMF", b"ALPH", b"VP8 ", b"VP8L"}


def strip_webp(data, orientation):
    size = 8 + int.from_bytes(data[4:8], "little")
    if size > len(data):
        raise ValueError("WebP 檔案不完整")
    # 簡單格式（第一個區塊不是 VP8X）只有一個影像區塊，後面的區塊都不要。
    extended = data[12:16] == b"VP8X"
    exif = orientation_exif(orientation)[6:] if extended else b""
    chunks = []
    pos = 12
    while pos < size:
        kind = data[pos : pos + 4]
        length = int.from_bytes(data[pos + 4 : pos + 8], "little")
        end = pos + 8 + length + length % 2
        if end > size:
            raise ValueError("WebP 區塊不完整")
        if kind in WEBP_KEPT_CHUNKS:
            chunks.append(data[pos:end])
        pos = end
        if not extended:
            break
    if extended:
        header = bytearray(chunks[0])
        # VP8X 旗標：0x08 是 EXIF，0x04 是 XMP。
        header[8] = header[8] & ~0x0C | (0x08 if exif else 0)
        chunks[0] = bytes(header)
    if exif:
        padding = b"\x00" * (len(exif) % 2)
        chunks.append(b"EXIF" + len(exif).to_bytes(4, "little") + exif + padding)
    body = b"WEBP" + b"".join(chunks)
    return b"RIFF" + len(body).to_bytes(4, "little") + body


IMAGE_TYPES = {
    "JPEG": ("jpg", strip_jpeg),
    "MPO": ("jpg", strip_jpeg),
    "PNG": ("png", strip_png),
    "WEBP": ("webp", strip_webp),
}


def validate_image(upload):
    if upload.size > MAX_IMAGE_BYTES:
        raise ValidationError("檔案超過 5 MB，請更換")
    upload.seek(0)
    data = upload.read()
    formats = ["JPEG", "PNG", "WEBP"]
    try:
        # 只讀檔頭與區段，不解碼整張圖，避免小檔案耗用大量記憶體或 CPU。
        with Image.open(BytesIO(data), formats=formats) as image:
            if image.width * image.height > MAX_IMAGE_PIXELS:
                raise ValidationError(TOO_MANY_PIXELS)
            ext, strip = IMAGE_TYPES[image.format]
            orientation = (
                None
                if image.format == "PNG"
                else read_orientation(image.info.get("exif", b""))
            )
            image.verify()
        cleaned = strip(data, orientation)
        with Image.open(BytesIO(cleaned), formats=formats) as image:
            image.verify()
    except ValidationError:
        raise
    except Image.DecompressionBombError as exc:
        raise ValidationError(TOO_MANY_PIXELS) from exc
    except Exception as exc:
        # Pillow 讀到損壞的檔案時會丟出各種例外，一律當成無法讀取的圖片。
        raise ValidationError(UNREADABLE_IMAGE) from exc
    return ContentFile(cleaned, name=f"{uuid4().hex}.{ext}")


class MultipleFileInput(forms.FileInput):
    allow_multiple_selected = True


class PhotosField(forms.Field):
    widget = MultipleFileInput
    kept_count = 0

    def clean(self, files):
        if not 1 <= self.kept_count + len(files) <= 5:
            raise ValidationError("請選擇 1–5 張實拍照。")
        images = []
        errors = []
        for index, file in enumerate(files, self.kept_count + 1):
            try:
                images.append(validate_image(file))
            except ValidationError as exc:
                errors.append(f"第 {index} 張：{exc.messages[0]}")
        if errors:
            raise ValidationError(errors)
        return images


class NotesField(forms.CharField):
    def to_python(self, value):
        # 瀏覽器送出時把換行改成 CRLF，先換回 LF，字數才和 maxlength 一致。
        if isinstance(value, str):
            value = value.replace("\r\n", "\n").replace("\r", "\n")
        return super().to_python(value)


class OrderedChoicesField(forms.MultipleChoiceField):
    def clean(self, value):
        selected = super().clean(value)
        return [key for key, _ in self.choices if key in selected]


class ConditionSelect(forms.RadioSelect):
    def create_option(self, name, value, *args, **kwargs):
        option = super().create_option(name, value, *args, **kwargs)
        option["description"] = CONDITION_GRADES[value][1]
        return option


class ListingForm(forms.Form):
    condition = forms.ChoiceField(
        label="書況", choices=CONDITIONS, widget=ConditionSelect
    )
    notes = NotesField(
        label="書況補充說明",
        max_length=200,
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="最多 200 字。寫出書況的細節，例如：第 3 章有幾頁螢光筆畫記。",
    )
    price = PriceField(
        label="售價",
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
            if name == "shipping":
                field.error_messages["required"] = "請至少選擇一種物流方式"
            elif name in ("payment", "condition"):
                field.error_messages["required"] = f"請選擇{field.label}"
            else:
                field.error_messages["required"] = f"請填寫{field.label}"
            if name in ("photos", "cover"):
                field.widget.attrs["accept"] = "image/jpeg,image/png,image/webp"

    def clean_price(self):
        price = self.cleaned_data["price"]
        if price < 50:
            raise ValidationError("售價最低 50 元")
        return price


class IsbnField(forms.CharField):
    def __init__(self):
        super().__init__(
            label="ISBN",
            max_length=20,
            strip=False,
            required=False,
            help_text="可填 10 碼或 13 碼，可含連字號",
        )

    def clean(self, value):
        return normalize_isbn(super().clean(value).strip())


class PublishForm(ListingForm):
    manual_required_fields = ("title", "category")
    field_order = [
        "publish_id",
        "title",
        "category",
        "author",
        "publisher",
        "edition",
        "isbn",
        "cover",
    ]
    publish_id = forms.UUIDField(
        label="發布識別碼", initial=uuid4, widget=forms.HiddenInput
    )
    title = forms.CharField(label="書名", max_length=100, required=False)
    category = forms.ModelChoiceField(
        label="分類",
        queryset=Category.objects.order_by("pk"),
        empty_label="請選擇",
        required=False,
    )
    author = forms.CharField(label="作者", max_length=100, required=False)
    publisher = forms.CharField(label="出版社", max_length=50, required=False)
    edition = forms.CharField(
        label="版次",
        max_length=20,
        required=False,
        help_text="例如：初版、第 3 版、修訂版",
    )
    isbn = IsbnField()
    cover = forms.FileField(
        label="封面圖",
        required=False,
        widget=forms.FileInput,
        help_text=(
            "JPEG、PNG 或 WebP，5 MB 以內。"
            "這是書本的封面，和下方的實拍照不同：實拍照要拍你手上的這本書。"
        ),
    )

    def clean(self):
        cleaned = super().clean()
        isbn = cleaned.get("isbn")
        book = (
            Book.objects.select_related("category").filter(isbn=isbn).first()
            if isbn
            else None
        )
        if book:
            for name in ("title", "category", "author", "publisher", "edition"):
                cleaned[name] = getattr(book, name)
        else:
            for name in self.manual_required_fields:
                if name in cleaned and not cleaned[name]:
                    self.add_error(name, self.fields[name].error_messages["required"])
        return cleaned

    def clean_cover(self):
        if len(self.files.getlist("cover")) > 1:
            raise ValidationError("請選擇一張封面圖。")
        cover = self.cleaned_data["cover"]
        return validate_image(cover) if cover else None


class EditListingForm(ListingForm):
    def __init__(self, *args, photos, **kwargs):
        super().__init__(*args, **kwargs)
        removed = set(self.data.getlist("remove_photos"))
        self.removed = [photo for photo in photos if str(photo.pk) in removed]
        self.kept = [photo for photo in photos if photo not in self.removed]
        self.fields["photos"].kept_count = len(self.kept)

    def clean(self):
        if len(self.removed) != len(set(self.data.getlist("remove_photos"))):
            raise ValidationError("實拍照已變更，請重新整理頁面。")
        cleaned = super().clean()
        book_fields = {
            "book",
            "book_id",
            "title",
            "author",
            "publisher",
            "edition",
            "category",
            "category_id",
            "isbn",
            "cover",
        }
        if book_fields.intersection(self.data) or "cover" in self.files:
            raise ValidationError("無法修改書籍資料或改成另一本書。")
        return cleaned
