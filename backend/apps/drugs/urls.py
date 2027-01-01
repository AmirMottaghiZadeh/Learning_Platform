from django.urls import path

from .views import AtcCodeListView, IngredientDetailView, IngredientListView, IranBrandByDrugView, IranBrandListView

urlpatterns = [
    path("drugs/", IngredientListView.as_view(), name="drug-list"),
    # brand routes first: "drugs/<slug>/" would otherwise swallow them
    path("drugs/brands/", IranBrandListView.as_view(), name="iran-brand-list"),
    path("drugs/brands/by-drug/<slug:slug>/", IranBrandByDrugView.as_view(), name="iran-brand-by-drug"),
    path("drugs/<slug:slug>/", IngredientDetailView.as_view(), name="drug-detail"),
    path("atc/", AtcCodeListView.as_view(), name="atc-list"),
]
