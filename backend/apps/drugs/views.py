"""Read-only drug-knowledge API.

Everything here is served from apps.drugs and carries no per-user state. The
learner-facing lesson taxonomy (ATC groups -> chapters -> progress) is built on
top of this in a later phase.
"""

from django.db.models import Count, Q
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import AtcCode, Ingredient, IranDrugBrand
from .review import with_review_status
from .serializers import (
    AtcCodeSerializer,
    IngredientDetailSerializer,
    IngredientListSerializer,
    IranDrugBrandSerializer,
)


class IngredientListView(generics.ListAPIView):
    serializer_class = IngredientListSerializer

    @extend_schema(
        parameters=[
            OpenApiParameter("search", str, description="Match name or RXCUI (prefix, case-insensitive)."),
            OpenApiParameter("atc", str, description="Filter by ATC code prefix, e.g. C09 or C09CA."),
        ]
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        qs = with_review_status(Ingredient.objects.all()).prefetch_related("atc_codes").order_by("name")
        search = self.request.query_params.get("search", "").strip()
        if search:
            qs = qs.filter(name__istartswith=search) | qs.filter(rxcui=search)
            qs = qs.distinct()
        atc = self.request.query_params.get("atc", "").strip().upper()
        if atc:
            qs = qs.filter(atc_codes__code__startswith=atc).distinct()
        return qs


class IngredientDetailView(generics.RetrieveAPIView):
    serializer_class = IngredientDetailSerializer
    lookup_field = "slug"

    def get_queryset(self):
        return with_review_status(Ingredient.objects.all()).select_related("chemistry").prefetch_related("atc_codes", "sections")


class AtcCodeListView(generics.ListAPIView):
    serializer_class = AtcCodeSerializer
    pagination_class = None

    @extend_schema(
        parameters=[
            OpenApiParameter("prefix", str, description="Only codes starting with this prefix."),
        ]
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        qs = AtcCode.objects.annotate(
            ingredient_count=Count("ingredients", distinct=True)
        ).order_by("code")
        prefix = self.request.query_params.get("prefix", "").strip().upper()
        if prefix:
            qs = qs.filter(code__startswith=prefix)
        return qs


class IranBrandListView(generics.ListAPIView):
    """Iranian market products (brand, generic name, supplier), searchable by
    any of the three. Served from the imported IFDA stock data."""

    serializer_class = IranDrugBrandSerializer

    @extend_schema(
        parameters=[
            OpenApiParameter("search", str, description="Match brand, generic name or supplier company."),
            OpenApiParameter("ingredient", str, description="Only brands of this ingredient_name."),
        ]
    )
    def get_queryset(self):
        qs = IranDrugBrand.objects.all()
        search = self.request.query_params.get("search", "").strip()
        if search:
            qs = qs.filter(
                Q(brand_name__icontains=search)
                | Q(generic_name__icontains=search)
                | Q(company__icontains=search)
            )
        ingredient = self.request.query_params.get("ingredient", "").strip()
        if ingredient:
            qs = qs.filter(ingredient_name=ingredient)
        return qs.order_by("brand_name", "generic_name", "company")


class IranBrandByDrugView(APIView):
    """Every Iranian brand of one drug, looked up by the drug's lesson slug.

    The lesson screen shows the brands of the drug it is already opening, so
    the client sends that slug and gets back the same ingredient's products.
    """

    @extend_schema(responses=IranDrugBrandSerializer(many=True))
    def get(self, request, slug):
        ingredient = Ingredient.objects.filter(slug=slug).only("id", "name", "rxcui").first()
        if ingredient is None:
            return Response([])
        brands = IranDrugBrand.objects.filter(
            Q(ingredient_rxcui=ingredient.rxcui) | Q(ingredient_name=ingredient.name)
        ).order_by("brand_name", "generic_name", "company")
        data = IranDrugBrandSerializer(brands, many=True).data
        return Response({"ingredient": ingredient.name, "count": len(data), "results": data})
