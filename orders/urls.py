from django.urls import path

from . import views

app_name = "orders"

urlpatterns = [
    path("", views.order_list, name="list"),
    path("new/<int:listing_pk>/", views.order_create, name="create"),
    path("<int:pk>/", views.order_detail, name="detail"),
    path("<int:pk>/ship/", views.order_ship, name="ship"),
    path("<int:pk>/cancel/", views.order_cancel, name="cancel"),
]
