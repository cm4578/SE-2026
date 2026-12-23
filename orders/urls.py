from django.urls import path

from . import views

app_name = "orders"

urlpatterns = [
    path("", views.order_list, name="list"),
    path("new/<int:listing_pk>/", views.order_create, name="create"),
    path("<int:pk>/", views.order_detail, name="detail"),
    path("<int:pk>/ship/", views.order_ship, name="ship"),
    path(
        "<int:pk>/confirm-receipt/", views.order_confirm_receipt, name="confirm_receipt"
    ),
    path("<int:pk>/cancel/", views.order_cancel, name="cancel"),
    path("<int:pk>/dispute/", views.order_dispute, name="dispute"),
    path(
        "<int:pk>/dispute/response/",
        views.order_dispute_response,
        name="dispute_response",
    ),
    path("<int:pk>/review/", views.order_review, name="review"),
]
