from django.urls import path

from . import views
from . import ai_views

app_name = "data_quality_center"

urlpatterns = [
    path("", views.queue, name="queue"),
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("mine/", views.my_requests, name="mine"),
    path("ai-settings/", ai_views.settings_view, name="ai_settings"),
    path("drugs/<slug:slug>/<str:field>/ai/", ai_views.suggest_view, name="ai_suggest"),
    path("review/", views.review_desk, name="review"),
    path("review/bulk/", views.review_bulk, name="review_bulk"),
    path("review/<int:pk>/", views.review_action, name="review_action"),
    path("review/<int:pk>/ai-sync/", views.review_sync, name="review_sync"),
    path("history/", views.history, name="history"),
    path("edits/<int:pk>/revert/", views.revert, name="revert"),
    path("drugs/<slug:slug>/", views.workspace, name="workspace"),
    path("drugs/<slug:slug>/chemistry/", views.chemistry_workspace, name="chemistry"),
    path("drugs/<slug:slug>/confirm-review/", views.confirm_drug_review, name="confirm_drug_review"),
    path("drugs/<slug:slug>/<str:field>/draft/", views.save_draft, name="save_draft"),
    path("drugs/<slug:slug>/<str:field>/submit/", views.submit, name="submit"),
    path("drugs/<slug:slug>/<str:field>/withdraw/", views.withdraw, name="withdraw"),
    path("drugs/<slug:slug>/<str:field>/discard/", views.discard, name="discard"),
]
