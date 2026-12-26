from django.urls import path

from apps.core.maintenance_urls import maintenance_response

# Served while the supplement and herbal stores are switched off
# (settings.SUPPLEMENTS_API_ENABLED is False).
urlpatterns = [
    path("supplements/categories/", maintenance_response),
    path("supplements/monographs/", maintenance_response),
    path("supplements/monographs/<int:ingredient_id>/", maintenance_response),
]
