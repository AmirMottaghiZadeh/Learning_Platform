from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.db import transaction
from django.utils import timezone
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.accounts.loadtest import is_loadtest_username
from apps.billing.enforcement import require_feature
from apps.lessons.data.study_topics import CATEGORIES
from apps.progress.planning import plan_from_onboarding, save_atc_plan
from apps.progress.serializers import AtcPlanConfigSerializer

from .models import (
    LearnerProfile,
    OneTimeCode,
    Role,
    RoleAssignment,
    SecurityAuditEvent,
    UserSession,
)
from .phone import InvalidPhone, normalize_phone
from .services import active_role_keys, ensure_default_learner_role


User = get_user_model()


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, min_length=settings.AUTH_PASSWORD_MIN_LENGTH)
    password_confirm = serializers.CharField(write_only=True, min_length=settings.AUTH_PASSWORD_MIN_LENGTH)
    name = serializers.CharField(write_only=True)

    class Meta:
        model = User
        fields = ["id", "name", "email", "password", "password_confirm"]

    def validate_email(self, value):
        email = value.strip().lower()
        if not email:
            raise serializers.ValidationError("ایمیل الزامی است.")
        if User.objects.filter(email__iexact=email).exists():
            raise serializers.ValidationError("این ایمیل قبلاً ثبت شده است.")
        return email

    def validate(self, attrs):
        if attrs["password"] != attrs["password_confirm"]:
            raise serializers.ValidationError({"password_confirm": "تکرار کلمه عبور یکسان نیست."})
        name = attrs.pop("name", "").strip()
        if not name:
            raise serializers.ValidationError({"name": "نام الزامی است."})
        parts = name.strip().split(" ", 1)
        attrs["first_name"] = parts[0]
        attrs["last_name"] = parts[1] if len(parts) > 1 else ""
        if not attrs.get("username"):
            attrs["username"] = attrs.get("email", "").split("@")[0]
        attrs["username"] = attrs["username"].strip()
        if not attrs["username"]:
            raise serializers.ValidationError({"name": "نام کاربری نمی‌تواند خالی باشد."})
        if is_loadtest_username(attrs["username"]):
            raise serializers.ValidationError({"name": "این نام کاربری رزرو شده است؛ نام دیگری انتخاب کنید."})
        if User.objects.filter(username__iexact=attrs["username"]).exists():
            raise serializers.ValidationError({"name": "این نام کاربری قبلاً ثبت شده است."})
        prospective_user = User(
            username=attrs["username"],
            email=attrs["email"],
            first_name=attrs["first_name"],
            last_name=attrs["last_name"],
        )
        validate_password(attrs["password"], user=prospective_user)
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        validated_data.pop("password_confirm")
        user = User.objects.create_user(
            username=validated_data["username"],
            email=validated_data["email"],
            password=validated_data["password"],
            first_name=validated_data["first_name"].strip(),
            last_name=validated_data["last_name"].strip(),
        )
        ensure_default_learner_role(user)
        # A new account, and only a new one, gets the sign-up gift -- the
        # same as SMS and email-code sign-ups.
        from apps.billing.services import grant_signup_gift
        grant_signup_gift(user)
        return user


class LearnerProfileSerializer(serializers.ModelSerializer):
    is_onboarded = serializers.BooleanField(read_only=True)

    class Meta:
        model = LearnerProfile
        fields = [
            "display_name",
            "study_field",
            "study_goal",
            "study_level",
            "language",
            "onboarded_at",
            "is_onboarded",
        ]
        read_only_fields = ["onboarded_at", "is_onboarded"]


class UserSerializer(serializers.ModelSerializer):
    roles = serializers.SerializerMethodField()
    profile = serializers.SerializerMethodField()
    phone = serializers.SerializerMethodField()
    # False right after signing up with an SMS code, until a password is
    # chosen -- the app keeps the user on "choose a password" until then.
    has_password = serializers.SerializerMethodField()
    # A throwaway account made while guest access is on (apps.billing.guest):
    # no password, no sign-in screens.
    is_guest = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id",
            "first_name",
            "last_name",
            "username",
            "email",
            "phone",
            "has_password",
            "is_guest",
            "roles",
            "profile",
        ]

    def get_is_guest(self, obj) -> bool:
        return hasattr(obj, "guest_account")

    def get_roles(self, obj) -> list[str]:
        return sorted(set(active_role_keys(obj)))

    def get_phone(self, obj) -> str | None:
        profile = getattr(obj, "learner_profile", None)
        return profile.phone if profile else None

    def get_has_password(self, obj) -> bool:
        return obj.has_usable_password()

    @extend_schema_field(LearnerProfileSerializer)
    def get_profile(self, obj):
        profile, _ = LearnerProfile.objects.get_or_create(
            user=obj,
            defaults={"display_name": obj.get_full_name() or obj.username},
        )
        return LearnerProfileSerializer(profile).data


class OnboardingSerializer(serializers.Serializer):
    """The onboarding answers, and the study plan they make (progress'
    planning.plan_from_onboarding): `daily_minutes` and `study_days` always,
    `exam_date` unless the goal is daily clinical review, and for term
    finals the `category_keys` of this term's subjects. An app that sends no
    plan fields (before this step existed) just saves the answers."""

    display_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    study_field = serializers.ChoiceField(choices=LearnerProfile.FIELD_CHOICES)
    study_goal = serializers.ChoiceField(choices=LearnerProfile.GOAL_CHOICES)
    study_level = serializers.ChoiceField(choices=LearnerProfile.LEVEL_CHOICES)
    language = serializers.ChoiceField(choices=["fa", "en"], required=False)
    exam_date = serializers.DateField(required=False, allow_null=True)
    daily_minutes = serializers.IntegerField(required=False, min_value=5, max_value=240)
    study_days = serializers.ListField(child=serializers.BooleanField(), min_length=7, max_length=7, required=False)
    category_keys = serializers.ListField(child=serializers.CharField(), required=False, default=list)

    def validate(self, attrs):
        if "daily_minutes" not in attrs and "study_days" not in attrs:
            return attrs
        errors = {}
        if "daily_minutes" not in attrs:
            errors["daily_minutes"] = "زمان روزانه لازم است."
        if not any(attrs.get("study_days") or []):
            errors["study_days"] = "دست‌کم یک روز مطالعه انتخاب کن."
        goal = attrs["study_goal"]
        if goal != "clinical":
            exam = attrs.get("exam_date")
            if not exam:
                errors["exam_date"] = "تاریخ آزمون لازم است."
            elif exam <= timezone.localdate():
                errors["exam_date"] = "تاریخ آزمون باید بعد از امروز باشد."
        if goal == "final":
            known = {c["key"] for c in CATEGORIES}
            keys = attrs.get("category_keys") or []
            if not keys:
                errors["category_keys"] = "دست‌کم یک دسته از درس‌های این ترم را انتخاب کن."
            elif any(k not in known for k in keys):
                errors["category_keys"] = "دستهٔ نامعتبر."
        if errors:
            raise serializers.ValidationError(errors)
        return attrs

    def save(self, **kwargs):
        user = self.context["request"].user
        profile, _ = LearnerProfile.objects.get_or_create(user=user)
        data = self.validated_data
        profile.study_field = data["study_field"]
        profile.study_goal = data["study_goal"]
        profile.study_level = data["study_level"]
        if data.get("display_name"):
            profile.display_name = data["display_name"]
        elif not profile.display_name:
            profile.display_name = user.get_full_name() or user.username
        if data.get("language"):
            profile.language = data["language"]
        if profile.onboarded_at is None:
            profile.onboarded_at = timezone.now()
        profile.save()
        if "daily_minutes" in data:
            plan_from_onboarding(
                user, data["study_goal"],
                exam_date=data.get("exam_date"),
                daily_minutes=data["daily_minutes"],
                days=data["study_days"],
                category_keys=data.get("category_keys") or [],
            )
        return profile


class LearningOnboardingSerializer(serializers.Serializer):
    language = serializers.ChoiceField(choices=["fa", "en"])
    learning_plan = AtcPlanConfigSerializer(allow_null=True)

    @transaction.atomic
    def save(self, **kwargs):
        request = self.context["request"]
        user = request.user
        profile, _ = LearnerProfile.objects.get_or_create(user=user)
        profile = LearnerProfile.objects.select_for_update().get(pk=profile.pk)
        user.learner_profile = profile
        if profile.onboarded_at:
            return profile
        plan = self.validated_data["learning_plan"]
        if plan is not None:
            require_feature(request, "stats")
            save_atc_plan(user, plan)
        profile.display_name = profile.display_name or user.get_full_name() or user.username
        profile.language = self.validated_data["language"]
        profile.onboarded_at = timezone.now()
        profile.save(update_fields=["display_name", "language", "onboarded_at", "updated_at"])
        return profile


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField(write_only=True)
    device_name = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=120,
    )


class AuthTokenResponseSerializer(serializers.Serializer):
    user = UserSerializer()
    access_token = serializers.CharField()
    refresh_token = serializers.CharField()
    token_type = serializers.CharField()
    access_expires_at = serializers.DateTimeField()
    refresh_expires_at = serializers.DateTimeField()
    session_id = serializers.UUIDField()


class RefreshSessionSerializer(serializers.Serializer):
    refresh_token = serializers.CharField()


class SessionSerializer(serializers.ModelSerializer):
    current = serializers.SerializerMethodField()
    is_active = serializers.BooleanField(read_only=True)
    addresses = serializers.SerializerMethodField()

    class Meta:
        model = UserSession
        fields = [
            "id",
            "device_name",
            "os_name", "os_version", "browser", "device_type", "client_platform", "surface", "addresses",
            "ip_address",
            "user_agent",
            "created_at",
            "last_used_at",
            "access_expires_at",
            "refresh_expires_at",
            "revoked_at",
            "current",
            "is_active",
        ]

    def get_current(self, obj) -> bool:
        current_session_id = self.context.get("current_session_id")
        return bool(current_session_id and obj.id == current_session_id)

    def get_addresses(self, obj) -> list[dict]:
        return [{"ip_address": address.ip_address, "first_seen_at": address.first_seen_at.isoformat(), "last_seen_at": address.last_seen_at.isoformat()} for address in obj.addresses.all()[:20]]


class SessionRevokeSerializer(serializers.Serializer):
    reason = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=120,
    )


class StepUpSerializer(serializers.Serializer):
    password = serializers.CharField(write_only=True)


class RoleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Role
        fields = ["key", "name", "description"]


class RoleAssignmentSerializer(serializers.ModelSerializer):
    role = serializers.CharField(source="role.key", read_only=True)
    username = serializers.CharField(source="user.username", read_only=True)

    class Meta:
        model = RoleAssignment
        fields = [
            "id",
            "user_id",
            "username",
            "role",
            "reason",
            "created_at",
            "expires_at",
            "revoked_at",
        ]


class RoleAssignmentCreateSerializer(serializers.Serializer):
    user_id = serializers.IntegerField()
    role = serializers.SlugRelatedField(
        slug_field="key",
        queryset=Role.objects.all(),
    )
    reason = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=255,
    )
    expires_at = serializers.DateTimeField(required=False, allow_null=True)

    def validate_user_id(self, value):
        if not User.objects.filter(id=value, is_active=True).exists():
            raise serializers.ValidationError("Active user was not found.")
        return value

    def validate_expires_at(self, value):
        if value is not None and value <= timezone.now():
            raise serializers.ValidationError(
                "Role expiry must be in the future."
            )
        return value


class RoleAssignmentRevokeSerializer(serializers.Serializer):
    reason = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=255,
    )


class SecurityAuditEventSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True)
    actor_username = serializers.CharField(
        source="actor.username",
        read_only=True,
    )

    class Meta:
        model = SecurityAuditEvent
        fields = [
            "id",
            "event_type",
            "user_id",
            "username",
            "actor_id",
            "actor_username",
            "session_id",
            "request_id",
            "ip_address",
            "user_agent",
            "metadata",
            "occurred_at",
        ]


class PhoneField(serializers.CharField):
    """A mobile number in any usual spelling, cleaned to "09xxxxxxxxx"."""

    def to_internal_value(self, data):
        try:
            return normalize_phone(super().to_internal_value(data))
        except InvalidPhone as exc:
            raise serializers.ValidationError(str(exc)) from exc


class OtpRequestSerializer(serializers.Serializer):
    phone = PhoneField()
    purpose = serializers.ChoiceField(choices=OneTimeCode.PURPOSE_CHOICES)


class OtpRequestResponseSerializer(serializers.Serializer):
    phone = serializers.CharField()
    code_length = serializers.IntegerField()
    expires_in = serializers.IntegerField()
    resend_in = serializers.IntegerField()


class OtpVerifySerializer(serializers.Serializer):
    phone = PhoneField()
    purpose = serializers.ChoiceField(choices=OneTimeCode.PURPOSE_CHOICES)
    code = serializers.CharField(max_length=10)
    device_name = serializers.CharField(required=False, allow_blank=True, max_length=120)


class EmailOtpRequestSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)


class EmailOtpVerifySerializer(EmailOtpRequestSerializer):
    code = serializers.CharField(min_length=6,max_length=10,write_only=True)
    device_name = serializers.CharField(required=False,allow_blank=True,max_length=120)
    recovery = serializers.BooleanField(required=False, default=False)


class EmailOtpRequestResponseSerializer(serializers.Serializer):
    email = serializers.EmailField()
    code_length = serializers.IntegerField()
    expires_in = serializers.IntegerField()
    resend_in = serializers.IntegerField()


class PasswordSetSerializer(serializers.Serializer):
    new_password = serializers.CharField(write_only=True)
    new_password_confirm = serializers.CharField(write_only=True)
    # Needed only when the session didn't just prove itself with an SMS code
    # (see PasswordSetView).
    current_password = serializers.CharField(write_only=True, required=False, allow_blank=True)
    # Asked together with the first password after a phone sign-up, which
    # has no other step that collects it.
    name = serializers.CharField(required=False, allow_blank=True, max_length=150)

    def validate(self, attrs):
        if attrs["new_password"] != attrs["new_password_confirm"]:
            raise serializers.ValidationError({"new_password_confirm": "تکرار رمز عبور یکسان نیست."})
        validate_password(attrs["new_password"], user=self.context.get("user"))
        return attrs


class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField()


class PasswordResetConfirmSerializer(serializers.Serializer):
    uid = serializers.CharField()
    token = serializers.CharField()
    new_password = serializers.CharField(write_only=True, min_length=settings.AUTH_PASSWORD_MIN_LENGTH)
    new_password_confirm = serializers.CharField(write_only=True, min_length=settings.AUTH_PASSWORD_MIN_LENGTH)

    def validate(self, attrs):
        if attrs["new_password"] != attrs["new_password_confirm"]:
            raise serializers.ValidationError(
                {"new_password_confirm": "تکرار کلمه عبور یکسان نیست."}
            )
        validate_password(attrs["new_password"], user=self.context.get("user"))
        return attrs


class PasswordResetResponseSerializer(serializers.Serializer):
    message = serializers.CharField()
