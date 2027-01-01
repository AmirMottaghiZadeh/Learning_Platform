from django.db import transaction
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.exceptions import NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.billing.enforcement import require_feature
from apps.core.exceptions import PlatformAPIError
from apps.drugs.data.atc_reference import ATC_L1
from apps.lessons.data.study_topics import STUDY_TOPICS
from apps.lessons.selectors import lesson_groups, l2_slug_index, topic_progress_from_group

from . import planning
from .models import Mistake, StudyPlanItem
from .selectors import dashboard, statistics
from .serializers import (
    AtcGroupSerializer,
    AtcPlanConfigSerializer,
    AtcPlanPreviewSerializer,
    DashboardSerializer,
    MistakeSerializer,
    PlanChapterSerializer,
    PlanTodaySerializer,
    StatisticsSerializer,
    StudyPlanItemSerializer,
    StudyPlanSaveResponseSerializer,
    StudyPlanSerializer,
)
from .services import get_plan


class DashboardView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=DashboardSerializer)
    def get(self, request):
        return Response(DashboardSerializer(dashboard(request.user)).data)


class StatisticsView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=StatisticsSerializer)
    def get(self, request):
        require_feature(request, "stats")
        return Response(StatisticsSerializer(statistics(request.user)).data)


class MistakeListView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=MistakeSerializer(many=True))
    def get(self, request):
        qs = Mistake.objects.filter(user=request.user)
        return Response(MistakeSerializer(qs, many=True).data)


class MistakeResolveView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=None, responses=MistakeSerializer)
    def post(self, request, mistake_id):
        try:
            mistake = Mistake.objects.get(pk=mistake_id, user=request.user)
        except Mistake.DoesNotExist:
            raise PlatformAPIError("No such mistake.", code="NOT_FOUND", status_code=404)
        if not mistake.resolved:
            mistake.resolved = True
            mistake.save(update_fields=["resolved", "last_seen"])
        return Response(MistakeSerializer(mistake).data)


class MistakeRestoreView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=None, responses=MistakeSerializer(many=True))
    def post(self, request):
        Mistake.objects.filter(user=request.user, resolved=True).update(resolved=False)
        qs = Mistake.objects.filter(user=request.user)
        return Response(MistakeSerializer(qs, many=True).data)


class StudyPlanView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=StudyPlanSerializer)
    def get(self, request):
        require_feature(request, "stats")
        return Response(StudyPlanSerializer(get_plan(request.user)).data)

    @extend_schema(request=StudyPlanSerializer, responses=StudyPlanSaveResponseSerializer)
    @transaction.atomic
    def put(self, request):
        require_feature(request, "stats")
        plan = get_plan(request.user)
        plan = type(plan).objects.select_for_update().get(pk=plan.pk)
        before = (plan.mode, list(plan.topic_keys), plan.deadline)
        serializer = StudyPlanSerializer(plan, data=request.data)
        serializer.is_valid(raise_exception=True)
        plan = serializer.save()
        plan.atc_groups = []
        # A new mode, topics or deadline is a new plan: "week 1" starts today.
        if plan.started_on is None or before != (plan.mode, list(plan.topic_keys), plan.deadline):
            plan.started_on = timezone.localdate()
        plan.rolled_over_on = None
        plan.save(update_fields=["started_on", "rolled_over_on", "atc_groups"])
        fits = planning.regenerate_items(request.user, plan)
        return Response({**serializer.data, "fits_deadline": fits})


class PlanGroupsView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=AtcGroupSerializer(many=True))
    def get(self, request):
        return Response(AtcGroupSerializer([
            {"code": code, "name_en": en, "name_fa": fa} for code, (en, fa) in ATC_L1.items()
        ], many=True).data)


class AtcPlanView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=AtcPlanConfigSerializer, responses=AtcPlanPreviewSerializer)
    def post(self, request):
        require_feature(request, "stats")
        config = AtcPlanConfigSerializer(data=request.data)
        config.is_valid(raise_exception=True)
        plan = getattr(request.user, "study_plan", None)
        _, preview = planning.atc_schedule(request.user, config.validated_data, plan)
        return Response(AtcPlanPreviewSerializer(preview).data)

    @extend_schema(request=AtcPlanConfigSerializer, responses=StudyPlanSerializer)
    @transaction.atomic
    def put(self, request):
        require_feature(request, "stats")
        config = AtcPlanConfigSerializer(data=request.data)
        config.is_valid(raise_exception=True)
        plan = planning.save_atc_plan(request.user, config.validated_data)
        return Response(StudyPlanSerializer(plan).data)


class PlanChapterView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=PlanChapterSerializer)
    def get(self, request, code):
        require_feature(request, "stats")
        steps = planning.chapter_plan(request.user, get_plan(request.user), code)
        if steps is None:
            raise NotFound()
        return Response(PlanChapterSerializer(steps).data)


class PlanTodayView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        parameters=[OpenApiParameter("brief", bool, description="Leave out the per-topic progress (the home screen's box).")],
        responses=PlanTodaySerializer,
    )
    def get(self, request):
        require_feature(request, "stats")
        plan = get_plan(request.user)
        items = planning.today_items(request.user, plan)
        # Build the lesson catalogue, the chapter slug index and the quiz
        # answer map once for the whole response; asking per topic rebuilt
        # them for every topic (and ran two quiz counts each).
        brief = request.query_params.get("brief") in {"1", "true"}
        topics = []
        if not brief:
            slug_index = l2_slug_index()
            groups = {
                group["code"]: group
                for group in lesson_groups(request.user, slug_index=slug_index)
            }
            quiz_rows = planning.quiz_accuracy_map(request.user)
            for topic in STUDY_TOPICS:
                if topic["key"] not in plan.topic_keys:
                    continue
                progress = topic_progress_from_group(groups.get(topic["key"]))
                topics.append({
                    "key": topic["key"],
                    "name_fa": topic["name_fa"],
                    "name_en": topic["name_en"],
                    "progress_pct": progress["pct"],
                    "mastery_pct": planning.topic_mastery(
                        request.user, topic["key"], slug_index=slug_index,
                        completion=progress["pct"], quiz_rows=quiz_rows,
                    ),
                })
        return Response(
            PlanTodaySerializer({
                "mode": plan.mode,
                "items": items,
                "total_minutes": sum(item.estimated_minutes for item in items),
                "topics": topics,
                "summary": planning.plan_summary(plan),
                "week": planning.week_overview(request.user, plan) if plan.mode != "none" else [],
            }).data
        )


class PlanItemCompleteView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=None, responses=StudyPlanItemSerializer)
    def post(self, request, item_id):
        try:
            item = planning.complete_item(request.user, item_id)
        except StudyPlanItem.DoesNotExist:
            raise PlatformAPIError("No such plan item.", code="NOT_FOUND", status_code=404)
        return Response(StudyPlanItemSerializer(item).data)


class PlanItemSkipView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=None, responses=StudyPlanItemSerializer)
    def post(self, request, item_id):
        try:
            item = planning.skip_item(request.user, item_id)
        except StudyPlanItem.DoesNotExist:
            raise PlatformAPIError("No such plan item.", code="NOT_FOUND", status_code=404)
        return Response(StudyPlanItemSerializer(item).data)
