from django.urls import path

from . import views

# 公開評價頁的網址是 /users/<編號>/reviews/，不放在要登入的 /orders/ 底下。
app_name = "reviews"

urlpatterns = [
    path("<int:pk>/reviews/", views.user_reviews, name="user"),
]
