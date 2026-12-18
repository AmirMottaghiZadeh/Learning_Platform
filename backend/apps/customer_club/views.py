"""The admin's customer club page: member registry, sms.ir settings and
promotional SMS campaigns. For platform administrators."""

from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.billing import services as billing
from apps.billing.console.views import platform_admin_required

from . import services
from .forms import CampaignForm, CustomerClubSettingsForm
from .models import CustomerClubCampaign, CustomerClubDelivery, CustomerClubMember, CustomerClubSettings


def _member_query(request):
    q = (request.GET.get("q") or "").strip()[:150]
    state = request.GET.get("state") or "all"
    if state not in {"all", "active", "inactive"}:
        state = "all"
    qs = CustomerClubMember.objects.select_related("profile__user")
    if q:
        qs = qs.filter(
            Q(first_name__icontains=q)
            | Q(last_name__icontains=q)
            | Q(phone__icontains=q)
            | Q(profile__display_name__icontains=q)
            | Q(profile__user__username__icontains=q)
            | Q(profile__user__email__icontains=q)
        )
    if state == "active":
        qs = qs.filter(is_active=True, profile__user__is_active=True)
    elif state == "inactive":
        qs = qs.filter(Q(is_active=False) | Q(profile__user__is_active=False))
    return qs.order_by("-joined_at", "-id"), q, state


def _page_context(request, *, settings_form, campaign_form, selected_ids=None, config=None):
    services.sync_if_needed()
    config = config or services.current_settings()
    members, q, state = _member_query(request)
    total_members = CustomerClubMember.objects.count()
    active_members = services.active_members().count()
    named_members = CustomerClubMember.objects.exclude(first_name="", last_name="").count()
    campaigns = list(CustomerClubCampaign.objects.all().order_by("-created_at", "-id")[:30])
    return {
        "config": config,
        "settings_form": settings_form,
        "campaign_form": campaign_form,
        "selected_ids": set(selected_ids or []),
        "members": Paginator(members, 50).get_page(request.GET.get("page")),
        "q": q,
        "state": state,
        "total_members": total_members,
        "active_members": active_members,
        "named_members": named_members,
        "campaigns": campaigns,
        "configured_problem": services.configuration_problem(config),
        "has_api_key": bool(config.effective_api_key),
        "effective_line": config.effective_line_number,
    }


@platform_admin_required
def dashboard(request):
    config = services.current_settings()
    selected_ids = []
    if request.method == "POST":
        form_kind = request.POST.get("form_kind")
        if form_kind == "settings":
            settings_form = CustomerClubSettingsForm(request.POST, instance=config)
            if settings_form.is_valid():
                cleaned = settings_form.cleaned_data
                with transaction.atomic():
                    locked = CustomerClubSettings.objects.select_for_update().get(pk=config.pk)
                    locked.enabled = bool(cleaned.get("enabled"))
                    locked.api_key = cleaned.get("api_key") or ""
                    locked.line_number = cleaned.get("line_number")
                    locked.save()
                billing.record(
                    request, "customer_club_settings", "تغییر تنظیمات باشگاه مشتریان",
                    details={"enabled": locked.enabled, "line_number": locked.line_number},
                )
                messages.success(request, "تنظیمات باشگاه مشتریان ذخیره شد.")
                return redirect("customer_club_admin:dashboard")
            # A failed ModelForm can mutate the instance; restore persisted
            # values while keeping the bound form and its field errors.
            config.refresh_from_db()
            campaign_form = CampaignForm()
        elif form_kind == "campaign":
            campaign_form = CampaignForm(request.POST)
            selected_ids = [int(value) for value in request.POST.getlist("member") if str(value).isdigit()]
            settings_form = CustomerClubSettingsForm(instance=config)
            if campaign_form.is_valid():
                data = campaign_form.cleaned_data
                if data["audience"] == CampaignForm.AUDIENCE_SELECTED and not selected_ids:
                    campaign_form.add_error("audience", "دست‌کم یک عضو را از جدول انتخاب کنید.")
                else:
                    try:
                        campaign = services.create_and_send_campaign(
                            title=data.get("title") or "",
                            message_text=data["message_text"],
                            created_by=request.user,
                            member_ids=selected_ids if data["audience"] == CampaignForm.AUDIENCE_SELECTED else None,
                            scheduled_at=data.get("scheduled_at"),
                            config=config,
                        )
                    except services.CustomerClubError as exc:
                        campaign_form.add_error(None, str(exc))
                    else:
                        billing.record(
                            request, "customer_club_campaign",
                            f"ارسال پیامک باشگاه مشتریان برای {campaign.total_count} نفر",
                            details={"campaign": campaign.pk, "sent": campaign.sent_count,
                                     "failed": campaign.failed_count, "cost": str(campaign.cost)},
                        )
                        if campaign.sent_count:
                            messages.success(
                                request,
                                f"پیامک برای {campaign.sent_count} نفر ارسال شد"
                                + (f" و {campaign.failed_count} نفر ناموفق بودند." if campaign.failed_count else "."),
                            )
                        else:
                            messages.error(request, "ارسال پیامک ناموفق بود؛ جزئیات در صفحهٔ کمپین آمده است.")
                        return redirect("customer_club_admin:campaign", pk=campaign.pk)
        else:
            settings_form = CustomerClubSettingsForm(instance=config)
            campaign_form = CampaignForm()
    else:
        settings_form = CustomerClubSettingsForm(instance=config)
        campaign_form = CampaignForm()
    return render(request, "customer_club/dashboard.html", _page_context(
        request, settings_form=settings_form, campaign_form=campaign_form,
        selected_ids=selected_ids, config=config,
    ))


@platform_admin_required
def campaign_detail(request, pk):
    campaign = get_object_or_404(
        CustomerClubCampaign.objects.select_related("created_by"), pk=pk
    )
    deliveries = campaign.deliveries.select_related("member")
    status = (request.GET.get("status") or "").strip()
    if status in {value for value, _ in CustomerClubDelivery.STATUS_CHOICES}:
        deliveries = deliveries.filter(status=status)
    page = Paginator(deliveries, 100).get_page(request.GET.get("page"))
    return render(request, "customer_club/campaign.html", {
        "campaign": campaign,
        "deliveries": page,
        "status": status,
        "statuses": CustomerClubDelivery.STATUS_CHOICES,
        "counts": {
            value: campaign.deliveries.filter(status=value).count()
            for value, _ in CustomerClubDelivery.STATUS_CHOICES
        },
    })


@require_POST
@platform_admin_required
def member_toggle(request, pk):
    member = get_object_or_404(CustomerClubMember, pk=pk)
    member.is_active = not member.is_active
    member.save(update_fields=["is_active", "updated_at"])
    billing.record(
        request, "customer_club_member", f"تغییر وضعیت عضویت {member.full_name or member.phone}",
        details={"member": member.pk, "active": member.is_active},
    )
    messages.success(request, "وضعیت عضویت به‌روزرسانی شد.")
    return redirect("customer_club_admin:dashboard")


@require_POST
@platform_admin_required
def check_credit(request):
    try:
        credit = services.check_credit(services.current_settings())
    except services.CustomerClubError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, f"اعتبار فعلی پنل SMS.ir: {credit}")
    return redirect(reverse("customer_club_admin:dashboard"))
