from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import LearnerProfile

from . import config, services
from . import gateways
from .gateways import ZibalGateway, ZarinpalGateway
from .models import AdminAction, BillingSettings, DiscountCode, Entitlement, Feature, Order, PaymentGateway, Plan, PlanFeature, PlanPrice

User = get_user_model()


class ConsoleTestCase(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(username="root", email="root@example.com", password="pw-123456")
        self.client.force_login(self.admin)
        self.learner = User.objects.create_user(username="learner", email="l@example.com", password="x")
        LearnerProfile.objects.create(user=self.learner, display_name="سارا محمدی", study_field="pharmacy", phone="09120000000")
        self.plan = Plan.objects.create(slug="clinical", name_fa="بالینی", status=Plan.STATUS_ACTIVE)
        PlanFeature.objects.create(plan=self.plan, feature=Feature.objects.get(key="lexicomp"))
        PlanPrice.objects.create(plan=self.plan, duration_days=30, price_toman=150_000)


class AccessTests(ConsoleTestCase):
    def test_staff_without_a_billing_role_cannot_enter_sales(self):
        self.client.logout()
        res = self.client.get(reverse("console:users"))
        self.assertRedirects(res, f"{reverse('manage:login')}?next={reverse('console:users')}", fetch_redirect_response=False)
        # staff get into the admin (for the data-quality desk) but not the sales tools
        staff = User.objects.create_user(username="staff", password="pw-123456", is_staff=True)
        self.client.force_login(staff)
        self.assertEqual(self.client.get(reverse("console:users")).status_code, 403)
        self.assertNotContains(self.client.get(reverse("manage:home")), reverse("console:users"))

    def test_login(self):
        self.client.logout()
        self.assertTrue(self.client.get(reverse("console:login"))["Location"].startswith(reverse("manage:login")))
        res = self.client.post(reverse("manage:login"), {"identifier": "root", "password": "pw-123456", "next": reverse("console:users")})
        self.assertRedirects(res, reverse("console:users"), fetch_redirect_response=False)


class UsersPageTests(ConsoleTestCase):
    def test_list_search_segments_and_drawer(self):
        services.grant(self.learner, self.plan, days=30, source=Entitlement.SOURCE_ADMIN)
        res = self.client.get(reverse("console:users"), {"q": "۰۹۱۲", "u": self.learner.pk})
        self.assertContains(res, "سارا محمدی")
        self.assertContains(res, "بالینی")
        self.assertContains(res, "پرونده‌ی کاربر")
        res = self.client.get(reverse("console:users"), {"seg": "blocked"})
        self.assertNotContains(res, "سارا محمدی")
        res = self.client.get(reverse("console:users"), {"seg": "subscribed"})
        self.assertContains(res, "سارا محمدی")

    def test_detail_page(self):
        res = self.client.get(reverse("console:user", args=[self.learner.pk]))
        self.assertContains(res, "سارا محمدی")
        self.assertContains(res, "دادن پلن یا محصول")

    def test_grant_extend_revoke_are_audited(self):
        res = self.client.post(reverse("console:user_grant", args=[self.learner.pk]), {"plan": self.plan.pk, "days": "30", "note": "هدیه"})
        self.assertEqual(res.status_code, 302)
        ent = Entitlement.objects.get(user=self.learner)
        self.assertEqual(ent.source, Entitlement.SOURCE_ADMIN)
        self.assertEqual(ent.granted_by, self.admin)
        first_end = ent.ends_at

        self.client.post(reverse("console:entitlement_extend", args=[self.learner.pk, ent.pk]), {"days": "۱۰"})
        ent.refresh_from_db()
        self.assertEqual((ent.ends_at - first_end).days, 10)

        self.client.post(reverse("console:entitlement_revoke", args=[self.learner.pk, ent.pk]))
        ent.refresh_from_db()
        self.assertIsNotNone(ent.revoked_at)
        self.assertEqual(
            list(AdminAction.objects.filter(target_user=self.learner).values_list("action", flat=True)),
            ["revoke", "extend", "grant"],
        )

    def test_custom_days_and_permanent_grants(self):
        self.client.post(reverse("console:user_grant", args=[self.learner.pk]), {"plan": self.plan.pk, "days": "30", "custom_days": "45"})
        self.client.post(reverse("console:user_grant", args=[self.learner.pk]), {"plan": self.plan.pk, "days": ""})
        ents = list(Entitlement.objects.filter(user=self.learner).order_by("id"))
        self.assertEqual((ents[0].ends_at - ents[0].starts_at).days, 45)
        self.assertIsNone(ents[1].ends_at)

    def test_block_signs_out_and_unblock(self):
        self.client.post(reverse("console:user_block", args=[self.learner.pk]), {"block": "1"})
        self.learner.refresh_from_db()
        self.assertFalse(self.learner.is_active)
        self.client.post(reverse("console:user_block", args=[self.learner.pk]), {"block": "0"})
        self.learner.refresh_from_db()
        self.assertTrue(self.learner.is_active)
        res = self.client.post(reverse("console:user_block", args=[self.admin.pk]), {"block": "1"}, follow=True)
        self.assertContains(res, "نمی‌توانید حساب خودتان")

    def test_logout_all(self):
        res = self.client.post(reverse("console:user_logout_all", args=[self.learner.pk]))
        self.assertEqual(res.status_code, 302)
        self.assertTrue(AdminAction.objects.filter(action="logout_all").exists())

    def test_export_csv(self):
        res = self.client.get(reverse("console:users_export"))
        body = res.content.decode("utf-8")
        self.assertTrue(body.startswith("﻿"))
        self.assertIn("سارا محمدی", body)
        self.assertIn("09120000000", body)


class PlanBuilderTests(ConsoleTestCase):
    def test_smart_search_is_selectable_and_advertised_for_plans_and_products(self):
        from .serializers import PlanSerializer
        feature = Feature.objects.get(key="smart_search")
        self.assertTrue(feature.is_wired)
        self.assertFalse(feature.countable)
        for kind in [Plan.KIND_PLAN, Plan.KIND_PRODUCT]:
            with self.subTest(kind=kind):
                plan = Plan.objects.create(slug="ai-" + kind, name_fa="سرچ هوشمند", kind=kind)
                url = reverse("console:plan_features", args=[plan.pk])
                response = self.client.get(url)
                self.assertContains(response, f'name="f_{feature.pk}"')
                self.assertContains(response, "سرچ هوشمند")
                self.assertContains(response, "اعتبار جداگانه")
                response = self.client.post(url, {f"f_{feature.pk}": "on", f"shown_{feature.pk}": "1",
                    f"listed_{feature.pk}": "on", f"label_{feature.pk}": "دسترسی به سرچ هوشمند"})
                self.assertEqual(response.status_code, 302)
                card = PlanSerializer(plan).data
                self.assertEqual([row["key"] for row in card["features"]], ["smart_search"])
                self.assertEqual(card["features"][0]["label_fa"], "دسترسی به سرچ هوشمند")
                self.assertIsNone(card["features"][0]["limit"])
                self.client.post(url, {})
                self.assertFalse(plan.plan_features.exists())

    def test_wizard_end_to_end(self):
        res = self.client.post(reverse("console:plan_new") + "?kind=plan", {
            "kind": "plan", "name_fa": "دانشجویی", "name_en": "Student", "slug": "", "tagline_fa": "", "audience": "pharmacy", "order": "5",
        })
        plan = Plan.objects.get(slug="student")
        self.assertRedirects(res, reverse("console:plan_features", args=[plan.pk]), fetch_redirect_response=False)
        self.assertEqual(plan.status, Plan.STATUS_HIDDEN)

        flash = Feature.objects.get(key="quiz")
        lessons = Feature.objects.get(key="lessons")
        self.assertContains(self.client.get(reverse("console:plan_features", args=[plan.pk])), "امکان کاملاً جدید")
        self.client.post(reverse("console:plan_features", args=[plan.pk]), {
            f"f_{flash.pk}": "on", f"limit_{flash.pk}": "۵۰", f"period_{flash.pk}": "day",
            f"f_{lessons.pk}": "on",
        })
        rows = {pf.feature.key: (pf.limit, pf.period) for pf in plan.plan_features.select_related("feature")}
        self.assertEqual(rows, {"quiz": (50, "day"), "lessons": (None, "day")})

        res = self.client.post(reverse("console:plan_prices", args=[plan.pk]), {"new_days": "90", "new_price": "۳۰۰٬۰۰۰"})
        self.assertRedirects(res, reverse("console:plan_review", args=[plan.pk]), fetch_redirect_response=False)
        price = plan.prices.get()
        self.assertEqual((price.duration_days, price.price_toman), (90, 300_000))

        self.assertContains(self.client.get(reverse("console:plan_review", args=[plan.pk])), "۳ ماهه")
        self.client.post(reverse("console:plan_review", args=[plan.pk]), {"status": "active"})
        plan.refresh_from_db()
        self.assertEqual(plan.status, Plan.STATUS_ACTIVE)
        self.assertContains(self.client.get(reverse("console:plans")), "دانشجویی")

    def test_cannot_publish_without_a_price(self):
        plan = Plan.objects.create(slug="empty", name_fa="خالی", status=Plan.STATUS_HIDDEN)
        self.client.post(reverse("console:plan_review", args=[plan.pk]), {"status": "active"})
        plan.refresh_from_db()
        self.assertEqual(plan.status, Plan.STATUS_HIDDEN)

    def test_free_plan_skips_prices(self):
        free = Plan.objects.get(is_free=True)
        res = self.client.get(reverse("console:plan_prices", args=[free.pk]))
        self.assertRedirects(res, reverse("console:plan_review", args=[free.pk]), fetch_redirect_response=False)

    def test_copy(self):
        self.client.post(reverse("console:plan_copy", args=[self.plan.pk]))
        copy = Plan.objects.exclude(pk=self.plan.pk).get(name_fa="بالینی (کپی)")
        self.assertEqual(copy.status, Plan.STATUS_HIDDEN)
        self.assertEqual(copy.plan_features.count(), 1)
        self.assertEqual(copy.prices.count(), 1)

    def test_everything_about_a_plan_is_editable(self):
        plan = self.plan
        lexi = Feature.objects.get(key="lexicomp")
        lessons = Feature.objects.get(key="lessons")
        self.client.post(reverse("console:plan_basics", args=[plan.pk]), {
            "kind": "plan", "name_fa": "بالینی پلاس", "name_en": "Clinical", "slug": "clinical", "tagline_fa": "برای کارورزی",
            "audience": "all", "order": "3", "badge_fa": "محبوب‌ترین", "cta_label_fa": "شروع اشتراک",
            "description_fa": "همهٔ مرجع‌های بالینی", "extra_lines_fa": "پشتیبانی در تلگرام\n\nبه‌روزرسانی ماهانه",
        })
        self.client.post(reverse("console:plan_features", args=[plan.pk]), {
            f"f_{lexi.pk}": "on", f"shown_{lexi.pk}": "1", f"listed_{lexi.pk}": "on", f"label_{lexi.pk}": "بررسی تداخل بی‌سقف",
            f"f_{lessons.pk}": "on", f"shown_{lessons.pk}": "1",
        })
        price = plan.prices.get()
        self.client.post(reverse("console:plan_prices", args=[plan.pk]), {
            f"price_{price.pk}": "۱۵۰٬۰۰۰", f"compare_{price.pk}": "۲۰۰۰۰۰", f"plabel_{price.pk}": "۲۵٪ کمتر", f"active_{price.pk}": "on",
        })
        plan.refresh_from_db()
        price.refresh_from_db()
        self.assertEqual((plan.name_fa, plan.badge_fa, plan.cta_label_fa), ("بالینی پلاس", "محبوب‌ترین", "شروع اشتراک"))
        self.assertEqual(plan.extra_lines, ["پشتیبانی در تلگرام", "به‌روزرسانی ماهانه"])
        rows = {pf.feature.key: (pf.label_fa, pf.is_listed) for pf in plan.plan_features.select_related("feature")}
        self.assertEqual(rows, {"lexicomp": ("بررسی تداخل بی‌سقف", True), "lessons": ("", False)})
        self.assertEqual((price.compare_at_toman, price.label_fa), (200_000, "۲۵٪ کمتر"))

        # the buyer sees it so on the site, and the catalogue says it too
        page = self.client.get("/plans/", HTTP_HOST="site.localhost").content.decode()
        for text in ("محبوب‌ترین", "همهٔ مرجع‌های بالینی", "بررسی تداخل بی‌سقف", "پشتیبانی در تلگرام", "شروع اشتراک", "۲۵٪ کمتر", "۲۰۰٬۰۰۰"):
            self.assertIn(text, page)
        self.assertNotIn("درسنامه", page.split("بالینی پلاس")[1].split("</article>")[0])
        from .serializers import PlanSerializer

        card = PlanSerializer(Plan.objects.prefetch_related("prices", "plan_features__feature").get(pk=plan.pk)).data
        self.assertEqual((card["badge_fa"], card["extra_lines"]), ("محبوب‌ترین", ["پشتیبانی در تلگرام", "به‌روزرسانی ماهانه"]))
        self.assertEqual(card["prices"][0]["compare_at_toman"], 200_000)

    def test_a_plan_nobody_bought_can_be_deleted(self):
        spare = Plan.objects.create(slug="spare", name_fa="یدک", status=Plan.STATUS_HIDDEN)
        self.assertContains(self.client.get(reverse("console:plan_review", args=[spare.pk])), "بله، حذف شود")
        self.assertRedirects(self.client.post(reverse("console:plan_delete", args=[spare.pk])), reverse("console:plans"),
                             fetch_redirect_response=False)
        self.assertFalse(Plan.objects.filter(pk=spare.pk).exists())
        self.assertTrue(AdminAction.objects.filter(action="plan_delete").exists())
        Order.objects.create(user=self.learner, plan=self.plan, amount_toman=1, payable_toman=1)
        self.client.post(reverse("console:plan_delete", args=[self.plan.pk]))
        self.assertTrue(Plan.objects.filter(pk=self.plan.pk).exists())

    def test_price_with_orders_is_retired_not_deleted(self):
        price = self.plan.prices.get()
        Order.objects.create(user=self.learner, plan=self.plan, price=price, amount_toman=1, payable_toman=1)
        self.client.post(reverse("console:plan_prices", args=[self.plan.pk]), {f"delete_{price.pk}": "on"})
        price.refresh_from_db()
        self.assertFalse(price.is_active)

    def test_six_month_duration_is_not_offered_anymore(self):
        res = self.client.get(reverse("console:plan_prices", args=[self.plan.pk]))
        self.assertNotContains(res, "۶ ماهه")
        self.assertContains(res, "۱ ماهه")
        self.assertContains(res, "۳ ماهه")
        self.assertContains(res, "۱ ساله")

    def test_data_migration_removes_six_month_prices_of_plus_and_pro_only(self):
        from importlib import import_module
        from types import SimpleNamespace

        from django.apps import apps
        from django.db import connection

        migrate = import_module("apps.billing.migrations.0015_remove_six_month_plus_pro_and_three_day_gift")
        plus = Plan.objects.create(slug="plus", name_fa="پلاس")
        pro = Plan.objects.create(slug="pro", name_fa="پرو")
        clinical = Plan.objects.create(slug="clinical-two", name_fa="بالینی")
        other = Plan.objects.create(slug="other", name_fa="سایر")
        plus_180 = PlanPrice.objects.create(plan=plus, duration_days=180, price_toman=1)
        plus_90 = PlanPrice.objects.create(plan=plus, duration_days=90, price_toman=1)
        pro_180 = PlanPrice.objects.create(plan=pro, duration_days=180, price_toman=1)
        Order.objects.create(user=self.learner, plan=pro, price=pro_180, amount_toman=1, payable_toman=1)
        clinical_180 = PlanPrice.objects.create(plan=clinical, duration_days=180, price_toman=1)
        other_180 = PlanPrice.objects.create(plan=other, duration_days=180, price_toman=1)
        row = BillingSettings.objects.create(signup_gift_plan=pro, signup_gift_days=30)

        migrate.apply(apps, SimpleNamespace(connection=connection))

        self.assertFalse(PlanPrice.objects.filter(pk=plus_180.pk).exists())
        self.assertTrue(PlanPrice.objects.filter(pk=plus_90.pk).exists())
        self.assertFalse(PlanPrice.objects.get(pk=pro_180.pk).is_active)
        self.assertTrue(PlanPrice.objects.filter(pk=clinical_180.pk).exists())
        self.assertTrue(PlanPrice.objects.filter(pk=other_180.pk).exists())
        row.refresh_from_db()
        self.assertEqual(row.signup_gift_days, 3)
        # The model's own default is three days too.
        self.assertEqual(BillingSettings.objects.create(signup_gift_plan=pro).signup_gift_days, 3)


class FeatureTests(ConsoleTestCase):
    def test_new_content_and_custom_features(self):
        self.client.post(reverse("console:feature_new"), {
            "name_fa": "بسته قلب", "key": "Cardio Pack", "kind": "content", "scope_type": "topic_category", "scope_category": "cardio-blood",
        })
        cardio = Feature.objects.get(key="cardio_pack")
        self.assertEqual((cardio.kind, cardio.scope_value), ("content", "cardio-blood"))
        self.assertTrue(cardio.is_wired)

        self.client.post(reverse("console:feature_new"), {
            "name_fa": "جزوه PDF", "key": "pdf_notes", "kind": "custom", "countable": "on", "unit_fa": "جزوه",
        })
        pdf = Feature.objects.get(key="pdf_notes")
        self.assertFalse(pdf.is_wired)
        self.assertTrue(pdf.countable)
        self.assertContains(self.client.get(reverse("console:features")), "در انتظار اتصال در کد")

        res = self.client.post(reverse("console:feature_new"), {"name_fa": "بی‌محتوا", "key": "x1", "kind": "content", "scope_type": "atc_prefix"}, follow=True)
        self.assertContains(res, "محتوای آن را مشخص کنید")

    def test_builtin_cannot_be_deleted_but_can_be_switched_off(self):
        quiz = Feature.objects.get(key="quiz")
        self.client.post(reverse("console:feature_edit", args=[quiz.pk]), {"op": "delete"})
        self.assertTrue(Feature.objects.filter(key="quiz").exists())
        self.client.post(reverse("console:feature_edit", args=[quiz.pk]), {"op": "toggle"})
        quiz.refresh_from_db()
        self.assertFalse(quiz.is_active)


class DiscountAndReportTests(ConsoleTestCase):
    def test_create_discount_with_jalali_dates(self):
        res = self.client.post(reverse("console:discounts"), {
            "code": "nowruz", "kind": "percent", "value": "۲۰", "max_uses": "100",
            "starts": "۱۴۰۵/۰۱/۰۱", "ends": "1405/01/13", "plans": [self.plan.pk], "note": "",
        })
        self.assertEqual(res.status_code, 302)
        code = DiscountCode.objects.get(code="NOWRUZ")
        self.assertEqual(code.percent, 20)
        self.assertEqual(timezone.localtime(code.starts_at, services.TEHRAN).date().isoformat(), "2026-03-21")
        self.assertEqual(list(code.plans.all()), [self.plan])
        res = self.client.post(reverse("console:discounts"), {"code": "BAD", "kind": "percent", "value": "150"})
        self.assertContains(res, "حداکثر ۱۰۰")

    def test_final_price_code_and_deleting_a_code(self):
        self.client.post(reverse("console:discounts"), {"code": "to99", "kind": "final", "value": "۹۹٬۰۰۰"})
        code = DiscountCode.objects.get(code="TO99")
        self.assertEqual((code.kind, code.final_price_toman, code.percent, code.amount_toman), ("final", 99_000, None, None))
        self.assertContains(self.client.get(reverse("console:discounts")), "قیمت می‌شود")
        order = Order.objects.create(user=self.learner, plan=self.plan, amount_toman=150_000, discount=code,
                                     discount_toman=51_000, payable_toman=99_000)
        self.client.post(reverse("console:discount_delete", args=[code.pk]))
        self.assertFalse(DiscountCode.objects.filter(pk=code.pk).exists())
        order.refresh_from_db()
        self.assertEqual((order.discount_id, order.discount_toman), (None, 51_000))
        self.assertTrue(AdminAction.objects.filter(action="discount_delete").exists())

    def test_sales_and_audit_pages(self):
        order = services.create_order(self.learner, self.plan.prices.get())
        services.mark_paid(order.pk, gateway="fake", ref_id="R1")
        res = self.client.get(reverse("console:sales"))
        self.assertContains(res, "۱۵۰٬۰۰۰ تومان")
        self.assertContains(res, "سارا محمدی")
        self.client.post(reverse("console:user_logout_all", args=[self.learner.pk]))
        self.assertContains(self.client.get(reverse("console:audit")), "خروج از همه‌ی دستگاه‌ها")


class DeleteUserTests(ConsoleTestCase):
    def delete(self, user, confirm="09120000000", password="pw-123456"):
        return self.client.post(reverse("console:user_delete", args=[user.pk]), {"confirm": confirm, "password": password}, follow=True)

    def test_detail_page_offers_deletion(self):
        res = self.client.get(reverse("console:user", args=[self.learner.pk]))
        self.assertContains(res, "حذف همیشگی کاربر")

    def test_deletes_everything_but_keeps_paid_orders_for_sales(self):
        paid = services.create_order(self.learner, self.plan.prices.get())
        services.mark_paid(paid.pk, gateway="fake", ref_id="R1")
        pending = services.create_order(self.learner, self.plan.prices.get())
        pk = self.learner.pk

        res = self.delete(self.learner, confirm="۰۹۱۲۰۰۰۰۰۰۰")  # Persian digits are fine
        self.assertContains(res, "حذف شد")
        self.assertFalse(User.objects.filter(pk=pk).exists())
        self.assertFalse(LearnerProfile.objects.filter(user_id=pk).exists())
        self.assertFalse(Entitlement.objects.filter(user_id=pk).exists())
        self.assertFalse(Order.objects.filter(pk=pending.pk).exists())
        paid.refresh_from_db()
        self.assertIsNone(paid.user)
        self.assertIn("سارا محمدی", paid.deleted_user_label)

        sales = self.client.get(reverse("console:sales"))
        self.assertContains(sales, "کاربر حذف‌شده")
        self.assertContains(sales, "۱۵۰٬۰۰۰ تومان")
        action = AdminAction.objects.get(action="user_delete")
        self.assertEqual(action.details["phone"], "09120000000")
        self.assertIn("سارا محمدی", action.summary)

    def test_wrong_confirmation_or_password_deletes_nothing(self):
        self.assertContains(self.delete(self.learner, confirm="09129999999"), "دقیق وارد کنید")
        self.assertContains(self.delete(self.learner, password="nope"), "رمز حساب درست نیست")
        self.assertTrue(User.objects.filter(pk=self.learner.pk).exists())

    def test_superusers_and_yourself_cannot_be_deleted(self):
        other = User.objects.create_superuser(username="boss", email="boss@example.com", password="x")
        self.assertContains(self.delete(other, confirm="boss@example.com"), "سوپریوزر از پنل حذف نمی‌شوند")
        self.assertContains(self.delete(self.admin, confirm="root@example.com"), "سوپریوزر از پنل حذف نمی‌شوند")
        self.assertTrue(User.objects.filter(pk=other.pk).exists())


class GatewayPageTests(ConsoleTestCase):
    MERCHANT = "11111111-2222-3333-4444-555555555555"

    def setUp(self):
        super().setUp()
        config.clear_cache()
        self.addCleanup(config.clear_cache)

    def save(self, **fields):
        data = {"password": "pw-123456", "enforcement": "env", "sales_enabled": "on", "return_url": ""}
        data.update(fields)
        return self.client.post(reverse("console:gateway"), data, follow=True)

    def add(self, kind, **fields):
        data = {"password": "pw-123456", "kind": kind, "priority": "10", "is_enabled": "on"}
        data.update(fields)
        return self.client.post(f"{reverse('console:gateway_new')}?kind={kind}", data, follow=True)

    def test_page_falls_back_to_the_environment_and_lists_what_a_gateway_asks_for(self):
        with self.settings(BILLING_GATEWAY="zarinpal", ZARINPAL_MERCHANT_ID="", SITE_PUBLIC_URL="https://pharmenta.ir"):
            config.clear_cache()
            res = self.client.get(reverse("console:gateway"))
        self.assertContains(res, "از تنظیمات سرور")
        self.assertContains(res, "https://pharmenta.ir/pay/callback/sep/")
        self.assertContains(res, "https://pharmenta.ir/pay/callback/zarinpal/")
        self.assertContains(res, "443")
        self.assertContains(res, "افزودن سامان (سپ)")

    def test_adding_a_gateway_needs_the_password_and_a_valid_id(self):
        res = self.add("sep", password="nope", merchant_id="21009876")
        self.assertContains(res, "رمز حساب درست نیست")
        self.assertContains(self.add("sep", merchant_id="abc"), "فقط رقم")
        self.assertContains(self.add("zarinpal", merchant_id="short"), "۳۶ کاراکتری")
        self.assertFalse(PaymentGateway.objects.exists())

        res = self.add("sep", merchant_id="۲۱۰۰۹۸۷۶", title="بانک سامان")
        gw = PaymentGateway.objects.get()
        self.assertEqual((gw.kind, gw.merchant_id, gw.title, gw.is_enabled), ("sep", "21009876", "بانک سامان", True))
        self.assertContains(res, "••••••••9876")
        self.assertNotContains(res, "21009876")
        self.assertEqual(AdminAction.objects.get(action="gateway_edit").details["after"]["merchant"], "••••••••9876")
        self.assertEqual([g.kind for g in config.enabled_gateways()], ["sep"])
        # one of each kind
        self.add("sep", merchant_id="21009999")
        self.assertEqual(PaymentGateway.objects.count(), 1)

    def test_zibal_can_be_added_and_tested(self):
        res = self.add("zibal", merchant_id="merchant-1")
        gw = PaymentGateway.objects.get()
        self.assertEqual((gw.kind, gw.merchant_id), ("zibal", "merchant-1"))
        self.assertContains(res, "مرچنت زیبال")
        with mock.patch.object(ZibalGateway, "test", return_value="زیبال درخواست را پذیرفت؛ مرچنت درست است."):
            res = self.client.post(reverse("console:gateway_test", args=[gw.pk]), follow=True)
        self.assertContains(res, "مرچنت درست است")
        gw.refresh_from_db()
        self.assertTrue(gw.last_test_ok)

    def test_editing_keeps_the_saved_id_when_left_empty_and_toggling_switches_it(self):
        self.add("zarinpal", merchant_id=self.MERCHANT, sandbox="on")
        gw = PaymentGateway.objects.get()
        self.assertTrue(gw.sandbox)
        self.client.post(reverse("console:gateway_edit", args=[gw.pk]), {"password": "pw-123456", "priority": "5", "is_enabled": "on"})
        gw.refresh_from_db()
        self.assertEqual((gw.merchant_id, gw.priority, gw.sandbox), (self.MERCHANT, 5, False))
        res = self.client.post(reverse("console:gateway_toggle", args=[gw.pk]), follow=True)
        self.assertContains(res, "هیچ درگاهی فعال نیست")
        self.assertEqual(config.enabled_gateways(), [])

    def test_general_settings_are_saved_and_audited(self):
        with self.settings(BILLING_ENFORCEMENT_ENABLED=False):
            self.save(enforcement="on", return_url="https://app.pharmenta.ir")
            cfg = config.current()
            self.assertTrue(cfg.enforcement)
            self.assertEqual(cfg.return_url, "https://app.pharmenta.ir")
            self.assertEqual(AdminAction.objects.get(action="gateway_settings").details["after"]["enforcement"], True)
            self.save()
            self.assertFalse(config.current().enforcement)
        self.assertContains(self.save(return_url="ftp://x"), "https://")
        self.assertContains(self.save(password="nope"), "رمز حساب درست نیست")

    def test_paused_sales_refuse_checkout(self):
        self.save(sales_enabled="")
        from rest_framework.test import APIClient

        api = APIClient()
        api.force_authenticate(self.learner)
        res = api.post("/api/v1/billing/checkout/", {"price_id": self.plan.prices.get().pk}, format="json")
        self.assertEqual(res.status_code, 503)
        self.assertEqual(res.json()["code"], "SALES_PAUSED")

    def test_connection_test_records_the_result_on_the_gateway(self):
        self.add("zarinpal", merchant_id=self.MERCHANT)
        gw = PaymentGateway.objects.get()
        with mock.patch.object(ZarinpalGateway, "_post", return_value={"data": {"code": 100, "authority": "A1"}, "errors": []}):
            res = self.client.post(reverse("console:gateway_test", args=[gw.pk]), follow=True)
        self.assertContains(res, "مرچنت‌کد درست است")
        gw.refresh_from_db()
        self.assertTrue(gw.last_test_ok)
        with mock.patch.object(ZarinpalGateway, "_post", return_value={"data": [], "errors": {"code": -9, "message": "merchant invalid"}}):
            res = self.client.post(reverse("console:gateway_test", args=[gw.pk]), follow=True)
        self.assertContains(res, "اتصال ناموفق")
        gw.refresh_from_db()
        self.assertFalse(gw.last_test_ok)

    def test_sep_connection_test_names_an_unregistered_ip(self):
        self.add("sep", merchant_id="21009876")
        gw = PaymentGateway.objects.get()
        with mock.patch.object(gateways, "_post_json", return_value={"status": -1, "errorCode": "-106", "errorDesc": "ip not allowed"}):
            res = self.client.post(reverse("console:gateway_test", args=[gw.pk]), follow=True)
        self.assertContains(res, "ip not allowed")
        with mock.patch.object(gateways, "_post_json", return_value={"status": 1, "token": "T"}):
            res = self.client.post(reverse("console:gateway_test", args=[gw.pk]), follow=True)
        self.assertContains(res, "IP سرور درست است")

    def test_sep_error_8_shows_the_outbound_ip_to_register(self):
        import io

        self.add("sep", merchant_id="21009876")
        gw = PaymentGateway.objects.get()
        with mock.patch.object(gateways, "_post_json", return_value={"status": -1, "errorCode": "8", "errorDesc": "x"}), \
                mock.patch("urllib.request.urlopen", side_effect=lambda *a, **k: io.BytesIO(b'{"ip": "185.9.8.7"}')):
            res = self.client.post(reverse("console:gateway_test", args=[gw.pk]), follow=True)
        self.assertContains(res, "IP خروجی فعلی سرور: 185.9.8.7")
        gw.refresh_from_db()
        self.assertIn("185.9.8.7", gw.last_test_message)

    def test_an_outbound_ip_that_changes_is_reported(self):
        import io

        answers = iter([b'{"ip": "185.1.1.1"}', b'{"ip": "185.2.2.2"}', b'{"ip": "185.1.1.1"}'])
        with mock.patch("urllib.request.urlopen", side_effect=lambda *a, **k: io.BytesIO(next(answers))):
            res = self.client.post(reverse("console:gateway_outbound_ip"), follow=True)
        self.assertContains(res, "ثابت نیست: 185.1.1.1، 185.2.2.2")

    def test_outbound_ip_is_looked_up_and_remembered(self):
        import io

        with mock.patch("urllib.request.urlopen", return_value=io.BytesIO(b'{"ip": "185.1.2.3"}')):
            res = self.client.post(reverse("console:gateway_outbound_ip"), follow=True)
        self.assertContains(res, "185.1.2.3", count=2)



class SignupGiftSettingTests(ConsoleTestCase):
    def setUp(self):
        super().setUp()
        config.clear_cache()
        self.addCleanup(config.clear_cache)
        self.pro = Plan.objects.create(slug="pro", name_fa="پرو")

    def save(self, plan, days, password="pw-123456"):
        return self.client.post(reverse("console:access"), {
            "op": "signup_gift", "gift_plan": plan.pk if plan else "", "gift_days": days, "password": password,
        }, follow=True)

    def test_the_gift_plan_and_days_are_saved_and_shown(self):
        res = self.save(self.pro, "۳")
        self.assertContains(res, "از ثبت‌نام بعدی اعمال می‌شود")
        row = BillingSettings.objects.get()
        self.assertEqual((row.signup_gift_plan, row.signup_gift_days), (self.pro, 3))
        self.assertContains(self.client.get(reverse("console:access")), f'value="{self.pro.pk}" selected')

    def test_turning_it_off_and_bad_input(self):
        self.save(self.pro, "3")
        self.save(None, "")
        self.assertIsNone(BillingSettings.objects.get().signup_gift_plan)
        self.assertContains(self.save(self.pro, "0"), "بین ۱ و ۳۶۵")
        self.assertContains(self.save(self.pro, "30", password="nope"), "رمز حساب درست نیست")
        self.assertIsNone(BillingSettings.objects.get().signup_gift_plan)
