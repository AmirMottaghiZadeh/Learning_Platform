from django.urls import path

from . import views

app_name = "customer_club_admin"
urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("campaigns/<int:pk>/", views.campaign_detail, name="campaign"),
    path("members/<int:pk>/toggle/", views.member_toggle, name="member_toggle"),
    path("credit/", views.check_credit, name="check_credit"),
]
