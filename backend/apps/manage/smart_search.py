"""Manage > App: choose the chat provider used by the app's smart search.

GapGPT keeps its server settings/credential file. Tars can use the
AI_LAB_TARS_API_KEY environment variable or a key saved here (encrypted,
never shown again). The selection is read fresh by every worker, so the next
search uses the chosen provider without a restart.
"""
import re

from django.conf import settings
from django.contrib import messages
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables

from apps.accounts.access import platform_admin
from apps.accounts.services import record_security_event
from apps.ai_lab import provider, provider_store

from . import access
from .views import login_url, manage_required


def _allowed(user):
    return access.is_super(user) or platform_admin(user)


def _forbidden(request):
    if not (request.user.is_authenticated and request.user.is_active):
        return redirect(login_url(request.get_full_path()))
    return render(request, "manage/forbidden.html", status=403)


@manage_required
@sensitive_post_parameters("tars_api_key")
@sensitive_variables()
def provider_settings(request):
    if not _allowed(request.user):
        return _forbidden(request)

    error = ""
    selected = provider_store.active_provider()
    form_provider = selected

    if request.method == "POST":
        form_provider = (request.POST.get("provider") or "").strip().lower()
        tars_api_key = (request.POST.get("tars_api_key") or "").strip()
        clear_key = request.POST.get("clear_tars_api_key") == "1"
        if form_provider not in {provider_store.PROVIDER_GAPGPT, provider_store.PROVIDER_TARS}:
            error = "یک سرویس از دو گزینه را انتخاب کنید."
        elif tars_api_key and not re.fullmatch(r"[A-Za-z0-9_.:-]{8,200}", tars_api_key):
            error = "کلید API معتبر نیست."
        elif tars_api_key and clear_key:
            error = "ورود کلید تازه و حذف کلید ذخیره‌شده را هم‌زمان انتخاب نکنید."
        else:
            env_key = str(getattr(settings, "AI_LAB_TARS_API_KEY", "") or "")
            current = provider_store.tars_config()
            # The key that will exist after this submission, including env.
            effective_key = bool(tars_api_key or env_key
                                 or (current["api_key"] and not clear_key))
            if form_provider == provider_store.PROVIDER_TARS and not effective_key:
                error = "برای فعال‌سازی Tars، کلید API را وارد کنید یا AI_LAB_TARS_API_KEY را در سرور تنظیم کنید."
            else:
                provider_store.save(form_provider, tars_api_key=tars_api_key,
                                    clear_tars_api_key=clear_key, user=request.user)
                record_security_event(
                    "ai_search_provider_changed", user=request.user, actor=request.user, request=request,
                    metadata={"provider": form_provider, "key_configured": bool(provider_store.tars_config()["api_key"]),
                              "key_changed": bool(tars_api_key), "key_cleared": bool(clear_key)})
                label = "Tars" if form_provider == provider_store.PROVIDER_TARS else "GapGPT"
                messages.success(request, f"سرویس پاسخ‌دهی سرچ هوشمند روی {label} ذخیره شد؛ جست‌وجوی بعدی از همین استفاده می‌کند.")
                return redirect("manage:smart_search_provider")

    active = provider_store.state()
    tars = provider_store.tars_config()
    try:
        gapgpt_key = provider.gapgpt_credentials().get("luna")
    except provider.ProviderError:
        gapgpt_key = ""
    context = {
        "error": error,
        "form_provider": form_provider,
        "state": active,
        "gapgpt": {"base_url": settings.AI_LAB_BASE_URL.strip().rstrip("/"),
                   "model": settings.AI_LAB_MODEL, "key_configured": bool(gapgpt_key)},
        "tars": {"base_url": tars["base_url"], "model": tars["model"],
                 "key_configured": bool(tars["api_key"]), "key_source": tars["key_source"],
                 "key_saved": active["tars_key_saved"]},
        "back_url": reverse("manage:home"),
    }
    return render(request, "manage/smart_search_provider.html", context)
