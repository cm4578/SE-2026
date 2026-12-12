from django.urls import path

from . import views

app_name = "catalog"

urlpatterns = [
    path("", views.home, name="home"),
    path("listings/mine/", views.my_listings, name="my_listings"),
    path("listings/new/", views.listing_create, name="listing_create"),
    path("listings/isbn-match/", views.isbn_match, name="isbn_match"),
    path(
        "listings/<int:pk>/manage/",
        views.listing_detail,
        {"managing": True},
        name="listing_manage",
    ),
    path("listings/<int:pk>/edit/", views.listing_edit, name="listing_edit"),
    path("listings/<int:pk>/unlist/", views.change_status, name="listing_unlist"),
    path(
        "listings/<int:pk>/relist/",
        views.change_status,
        {"relist": True},
        name="listing_relist",
    ),
    path("listings/<int:pk>/", views.listing_detail, name="listing_detail"),
]
