import logging
from contextlib import contextmanager
from math import ceil

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import NON_FIELD_ERRORS, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from accounts.models import User
from config.notices import pop_notice
from orders.models import Order
from orders.services import rating_summary, sync_orders, sync_shipping_deadlines

from .forms import (
    EditListingForm,
    IsbnField,
    ListingSearchForm,
    PublishForm,
    isbn_digits,
)
from .models import CONDITION_GRADES, PAYMENT, SHIPPING, Book, Listing

logger = logging.getLogger(__name__)

HOME_PAGE_SIZE = 12
LISTING_FIELDS = ("condition", "notes", "price", "payment", "shipping")


class SellerIneligible(Exception):
    pass


def requested_page(value) -> int:
    try:
        return max(int(value), 1)
    except (TypeError, ValueError):
        return 1


def public_listings(query):
    sync_shipping_deadlines(Order.objects.all())
    listings = Listing.objects.filter(Listing.PUBLIC)
    if query:
        match = Q(book__title__icontains=query) | Q(book__author__icontains=query)
        isbn = isbn_digits(query)
        if len(isbn) in (10, 13):
            match |= Q(book__isbn=isbn)
        listings = listings.filter(match)
    return listings


def home(request):
    form = ListingSearchForm(request.GET)
    form.is_valid()
    data = form.cleaned_data
    on_sale = public_listings(data["q"]) if "q" in data else Listing.objects.none()
    if category := data.get("category"):
        on_sale = on_sale.filter(book__category=category)
    if (minimum := data.get("min_price")) is not None:
        on_sale = on_sale.filter(price__gte=minimum)
    if (maximum := data.get("max_price")) is not None:
        on_sale = on_sale.filter(price__lte=maximum)
    has_filters = bool(
        data.get("q") or category or minimum is not None or maximum is not None
    )
    # 「看更多刊登」把要顯示的筆數加 12 筆，重新整理後仍然看得到前面已載入的刊登。
    total = on_sale.count()
    last_page = max(ceil(total / HOME_PAGE_SIZE), 1)
    shown = min(requested_page(request.GET.get("page")), last_page) * HOME_PAGE_SIZE
    listings = list(
        on_sale.select_related("book")
        .prefetch_related("photos")
        .order_by("-published_at", "-pk")[:shown]
    )
    return render(
        request,
        "catalog/home.html",
        {
            "form": form,
            "has_filters": has_filters,
            "listings": listings,
            "next_page": shown // HOME_PAGE_SIZE + 1 if shown < total else None,
            "first_new": shown + 1,
        },
    )


def store_image(field, upload, files):
    # 先記下預定路徑，儲存後再更新為實際路徑；寫到一半失敗也能嘗試清除。
    storage = field.storage
    name = field.field.generate_filename(field.instance, upload.name)
    name = storage.get_available_name(name, max_length=field.field.max_length)
    files.append((storage, name))
    stored = storage.save(name, upload, max_length=field.field.max_length)
    files[-1] = (storage, stored)
    setattr(field.instance, field.field.attname, stored)


def delete_images(files):
    for storage, name in files:
        try:
            storage.delete(name)
        except Exception:
            logger.exception("無法清除刊登圖片 %s", name)


@contextmanager
def image_transaction():
    files = []
    try:
        with transaction.atomic():
            yield files
    except BaseException:
        # 包含處理請求逾時被中止的情形，資料庫回滾時也要清掉本次寫入的圖片。
        delete_images(files)
        raise


def add_photos(listing, uploads, files, start=1):
    for position, upload in enumerate(uploads, start):
        photo = listing.photos.model(listing=listing, position=position)
        store_image(photo.image, upload, files)
        photo.save()


def save_listing(data, seller):
    with image_transaction() as files:
        fields = {
            key: data[key]
            for key in ("title", "category", "author", "publisher", "edition")
        }
        # 先寫入再處理 ISBN 衝突，避免 SQLite 併發時從讀取交易升級為寫入交易。
        try:
            with transaction.atomic():
                book = Book.objects.create(isbn=data["isbn"], **fields)
            created = True
        except IntegrityError:
            book = (
                Book.objects.filter(isbn=data["isbn"]).first() if data["isbn"] else None
            )
            if book is None:
                raise
            created = False
        # 寫入書目取得 SQLite 寫入鎖後再查一次，避免驗證表單時賣家才提出申請。
        seller.refresh_from_db()
        if not seller.can_sell():
            raise SellerIneligible
        if created and data["cover"]:
            store_image(book.cover, data["cover"], files)
            book.save(update_fields=["cover"])
        listing = Listing.objects.create(
            publish_id=data["publish_id"],
            book=book,
            seller=seller,
            **{key: data[key] for key in LISTING_FIELDS},
        )
        add_photos(listing, data["photos"], files)
        return listing


def publish_once(seller, form):
    publish_id = form.cleaned_data["publish_id"]
    previous = Listing.objects.filter(seller=seller, publish_id=publish_id)
    listing = previous.first()
    created = False
    if listing is None and form.is_valid():
        try:
            listing = save_listing(form.cleaned_data, seller)
            created = True
        except IntegrityError:
            # 同時送出的另一個請求可能已經完成相同的刊登。
            listing = previous.first()
            if listing is None:
                raise
    return listing, created


def publish_redirect(url, json_response, *, published):
    if json_response:
        return JsonResponse({"url": url, "published": published})
    return redirect(url)


def published_response(request, listing, created, json_response):
    tag = f"listing-{listing.pk}"
    if created:
        messages.success(request, "已發布刊登", extra_tags=tag)
    else:
        messages.info(
            request,
            "這份表單已經發布過。以下是先前發布的刊登。"
            "要刊登另一本書，請重新開啟發布表單。",
            extra_tags=tag,
        )
    return publish_redirect(
        reverse("catalog:listing_detail", args=[listing.pk]),
        json_response,
        published=True,
    )


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def listing_create(request):
    if not request.user.can_sell():
        return render(request, "catalog/unverified.html")
    form = (
        PublishForm(request.POST, request.FILES)
        if request.method == "POST"
        else PublishForm()
    )
    json_response = request.headers.get("Accept") == "application/json"
    if form.is_bound:
        if "publish_id" in form.errors:
            messages.error(
                request,
                "表單已失效，已重新開啟發布表單，請重新填寫。",
                extra_tags="expired-publish-form",
            )
            return publish_redirect(
                reverse("catalog:listing_create"), json_response, published=False
            )

        try:
            listing, created = publish_once(request.user, form)
        except SellerIneligible:
            return render(request, "catalog/unverified.html")
        if listing is not None:
            return published_response(request, listing, created, json_response)
    if form.is_bound and json_response:
        errors = {
            name: form.errors[name]
            for name in (NON_FIELD_ERRORS, *form.fields)
            if name in form.errors
        }
        return JsonResponse({"errors": errors}, status=422)
    return render(request, "catalog/publish.html", {"form": form})


@never_cache
@login_required
@require_GET
def isbn_match(request):
    if not request.user.can_sell():
        return JsonResponse({"match": False}, status=403)
    try:
        isbn = IsbnField().clean(request.GET.get("isbn"))
    except ValidationError as error:
        return JsonResponse({"title": None, "error": error.messages[0]})
    book = Book.objects.filter(isbn=isbn).first() if isbn else None
    if not book:
        return JsonResponse({"title": None})
    return JsonResponse(
        {
            "title": book.title,
            "category": book.category_id,
            "author": book.author,
            "publisher": book.publisher,
            "edition": book.edition,
            "cover": book.cover.url if book.cover else None,
        }
    )


def owned_listing(request, pk):
    if not request.user.is_authenticated:
        raise Http404
    sync_orders(Order.objects.filter(listing_id=pk, listing__seller=request.user))
    return get_object_or_404(
        Listing.objects.select_related("book__category", "seller"),
        pk=pk,
        seller=request.user,
    )


@never_cache
@require_GET
def listing_detail(request, pk, managing=False):
    if managing:
        listing = owned_listing(request, pk)
    else:
        sync_shipping_deadlines(Order.objects.filter(listing_id=pk))
        listing = get_object_or_404(
            Listing.objects.select_related("book__category", "seller").annotate(
                is_public=Listing.PUBLIC
            ),
            pk=pk,
        )
    if not managing and not listing.is_public:
        return render(request, "catalog/unavailable.html")
    # 回應遺失時，首次成功提示可能還在佇列，只顯示這筆刊登最近一次的結果。
    notice = (
        pop_notice(request, f"listing-{pk}")
        if request.user.pk == listing.seller_id
        else None
    )
    return render(
        request,
        "catalog/listing_detail.html",
        {
            "listing": listing,
            "managing": managing,
            "can_relist": managing
            and listing.status == "已下架"
            and not listing.admin_restricted
            and request.user.can_sell(),
            "nav_current": "listings" if managing else None,
            "notice": notice,
            "seller_rating": rating_summary(listing.seller),
            "photos": list(listing.photos.all()),
            "description": CONDITION_GRADES[listing.condition][1],
            "shipping": "、".join(
                label for key, label in SHIPPING if key in listing.shipping
            ),
            "payment": "、".join(
                label for key, label in PAYMENT if key in listing.payment
            ),
        },
    )


@never_cache
@login_required
@require_GET
def my_listings(request):
    sync_orders(Order.objects.filter(listing__seller=request.user))
    listings = (
        Listing.objects.filter(seller=request.user)
        .select_related("book")
        .prefetch_related("photos")
        .order_by("-published_at", "-pk")
    )
    return render(
        request,
        "catalog/my_listings.html",
        {"listings": listings, "nav_current": "listings"},
    )


@require_POST
def change_status(request, pk, relist=False):
    listing = owned_listing(request, pk)
    current, target = ("已下架", "上架中") if relist else ("上架中", "已下架")
    tag = f"listing-{pk}"
    if relist and not request.user.can_sell():
        messages.error(request, "目前無法重新上架。", extra_tags=tag)
        return redirect("catalog:listing_manage", pk=pk)
    listings = Listing.objects.filter(
        pk=listing.pk, seller=request.user, status=current
    )
    # 申請刪除帳號期間仍可下架，只有重新上架要檢查賣家資格（Q108）。
    if relist:
        # 初次檢查後仍可能提出刪除申請，賣家資格須與刊登狀態一起比對。
        listings = listings.filter(
            admin_restricted=False, seller__in=User.objects.eligible_sellers()
        )
    if listings.update(status=target):
        messages.success(request, "已重新上架" if relist else "已下架", extra_tags=tag)
    elif relist and listing.status == current:
        messages.error(request, "目前無法重新上架。", extra_tags=tag)
    else:
        messages.error(request, "刊登狀態已變更，操作未完成。", extra_tags=tag)
    return redirect("catalog:listing_manage", pk=pk)


def update_listing(listing, form):
    if not listing.can_edit():
        return False
    data = form.cleaned_data
    fields = {key: data[key] for key in LISTING_FIELDS}
    # 原樣儲存時不改版本，買家的下單頁才不會誤提醒刊登已修改。
    if (
        not form.removed
        and not data["photos"]
        and all(getattr(listing, key) == value for key, value in fields.items())
    ):
        return True
    with image_transaction() as files:
        # 先用條件更新取得寫入權，避免 SQLite 讀取後再升級成寫入交易。
        updated = Listing.objects.filter(
            pk=listing.pk,
            seller_id=listing.seller_id,
            status=listing.status,
            revision=listing.revision,
        ).update(revision=listing.revision + 1, **fields)
        if not updated:
            return False
        if form.removed:
            obsolete = [(p.image.storage, p.image.name) for p in form.removed]
            listing.photos.filter(pk__in=[p.pk for p in form.removed]).delete()
            transaction.on_commit(lambda: delete_images(obsolete))
            for position, photo in enumerate(form.kept, 1):
                if photo.position != position:
                    photo.position = position
                    photo.save(update_fields=["position"])
        add_photos(listing, data["photos"], files, len(form.kept) + 1)
    return True


@never_cache
@require_http_methods(["GET", "POST"])
def listing_edit(request, pk):
    listing = owned_listing(request, pk)
    tag = f"listing-{pk}"
    url = reverse("catalog:listing_manage", args=[pk])
    ajax = request.headers.get("Accept") == "application/json"
    if not listing.can_edit():
        messages.error(request, "目前無法編輯這筆刊登。", extra_tags=tag)
        return JsonResponse({"url": url}) if ajax else redirect(url)
    if request.method == "POST" and request.POST.get("revision", "0") != str(
        listing.revision
    ):
        messages.error(request, "刊登內容已變更，未儲存修改。", extra_tags=tag)
        return JsonResponse({"url": url}) if ajax else redirect(url)
    photos = list(listing.photos.all())
    form = EditListingForm(
        request.POST if request.method == "POST" else None,
        request.FILES or None,
        photos=photos,
        initial={key: getattr(listing, key) for key in LISTING_FIELDS},
    )
    if form.is_valid():
        if update_listing(listing, form):
            messages.success(request, "已儲存刊登", extra_tags=tag)
        else:
            messages.error(request, "刊登狀態已變更，未儲存修改。", extra_tags=tag)
        return JsonResponse({"url": url}) if ajax else redirect(url)
    if form.is_bound and ajax:
        return JsonResponse({"errors": dict(form.errors)}, status=422)
    return render(
        request,
        "catalog/publish.html",
        {"form": form, "listing": listing, "photos": photos, "nav_current": "listings"},
    )
