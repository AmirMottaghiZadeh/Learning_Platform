from django.conf import settings
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.generic import RedirectView
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from apps.core.prometheus import metrics_view
from apps.manage.views import moved
from apps.website import views_public

urlpatterns = [
    path("", RedirectView.as_view(url="/api/v1/docs/", permanent=False)),
    # Prometheus scrape target. Answers 404 unless METRICS_ENABLED and a
    # METRICS_TOKEN are both set, so an unconfigured deployment exposes nothing.
    path("metrics", metrics_view, name="metrics"),
    path("admin/", admin.site.urls),
    path("api/v1/schema/", SpectacularAPIView.as_view(), name="api-v1-schema"),
    path("api/v1/docs/", SpectacularSwaggerView.as_view(url_name="api-v1-schema"), name="api-v1-docs"),
    path("api/v1/", include("config.api_urls")),
    # Backward-compatible unversioned aliases.
    path("api/auth/", include("apps.accounts.urls")),
    path("api/", include("apps.drugs.urls")),
    path("api/", include("apps.lessons.urls")),
    path("api/", include("apps.progress.urls")),
    path("api/", include("apps.uptodate.urls")),
]

if settings.QUIZ_API_ENABLED:
    urlpatterns.append(path("api/", include("apps.quiz.urls")))
else:
    urlpatterns.append(path("api/", include("apps.core.quiz_maintenance_urls")))


# The admin: one sign-in and home (apps.manage), with every tool under it --
# the sales console, the site's content panel and the data-quality desk.
urlpatterns += [
    path("manage/app/support/", include("apps.support.admin_urls")),
    path("manage/site/", include("apps.website.panel.urls")),
    path("manage/app/customer-club/", include("apps.customer_club.manage_urls")),
    path("manage/app/", include("apps.announcements.manage_urls")),
    path("manage/", include("apps.manage.urls")),
    # The panel's pictures, served here too so its pages show them.
    path("media/<int:pk>/<str:name>", views_public.media, name="api-media"),
]
if settings.DATA_QUALITY_CENTER_ENABLED:
    urlpatterns.append(path("manage/data/", include("apps.data_quality_center.urls")))
if settings.BILLING_CONSOLE_ENABLED:
    urlpatterns.append(path("manage/sales/", include("apps.billing.console.urls")))
    urlpatterns.append(path("manage/app/search-credit/", include("apps.ai_wallet.console_urls")))

# Where the tools used to be.
urlpatterns += [
    re_path(r"^ops/data-quality/(?P<rest>.*)$", moved("data")),
    re_path(r"^ops/(?P<rest>.*)$", moved("sales")),
]
