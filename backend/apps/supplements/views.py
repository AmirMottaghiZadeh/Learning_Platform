from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.exceptions import PlatformAPIError

from . import services


STORE_PARAMETER = OpenApiParameter(
    "store",
    str,
    OpenApiParameter.QUERY,
    required=True,
    description="Which shelf: supplement or herbal.",
)


def _store(request):
    store = request.query_params.get("store", "")
    if store not in services.STORES:
        raise PlatformAPIError(
            "store must be 'supplement' or 'herbal'.", code="INVALID_STORE", status_code=400
        )
    return store


class StoreMixin(APIView):
    permission_classes = [IsAuthenticated]

    def handle_exception(self, exc):
        if isinstance(exc, services.UnknownStore):
            exc = PlatformAPIError(
                "store must be 'supplement' or 'herbal'.", code="INVALID_STORE", status_code=400
            )
        elif isinstance(exc, services.StoreUnavailable):
            exc = PlatformAPIError(
                "The supplement snapshot is not available.", code="STORE_UNAVAILABLE", status_code=503
            )
        elif isinstance(exc, services.MonographNotFound):
            exc = PlatformAPIError("No such monograph.", code="NOT_FOUND", status_code=404)
        return super().handle_exception(exc)


class SupplementCategoriesView(StoreMixin):
    @extend_schema(parameters=[STORE_PARAMETER])
    def get(self, request):
        store = _store(request)
        return Response({"store": store, "categories": services.categories(store)})


class SupplementMonographsView(StoreMixin):
    @extend_schema(
        parameters=[
            STORE_PARAMETER,
            OpenApiParameter("category", str, OpenApiParameter.QUERY, required=False),
            OpenApiParameter("q", str, OpenApiParameter.QUERY, required=False),
        ]
    )
    def get(self, request):
        store = _store(request)
        category = request.query_params.get("category") or None
        query = request.query_params.get("q") or None
        return Response({"store": store, "items": services.monographs(store, category=category, query=query)})


class SupplementMonographView(StoreMixin):
    @extend_schema(
        parameters=[
            STORE_PARAMETER,
            OpenApiParameter("q", str, OpenApiParameter.QUERY, required=False),
        ]
    )
    def get(self, request, ingredient_id):
        store = _store(request)
        return Response(
            services.monograph(store, ingredient_id, product_query=request.query_params.get("q"))
        )
