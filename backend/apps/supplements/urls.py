from django.urls import path

from .views import SupplementCategoriesView, SupplementMonographView, SupplementMonographsView

urlpatterns = [
    path("supplements/categories/", SupplementCategoriesView.as_view(), name="supplement-categories"),
    path("supplements/monographs/", SupplementMonographsView.as_view(), name="supplement-monographs"),
    path(
        "supplements/monographs/<int:ingredient_id>/",
        SupplementMonographView.as_view(),
        name="supplement-monograph",
    ),
]
