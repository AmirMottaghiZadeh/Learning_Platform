import logging

from django.contrib.auth import get_user_model
from django.db.models.signals import post_save
from django.dispatch import receiver

from apps.accounts.models import LearnerProfile

logger = logging.getLogger(__name__)


@receiver(post_save, sender=LearnerProfile, dispatch_uid="customer_club.sync_profile")
def sync_club_profile(sender, instance, **kwargs):
    from .services import sync_profile

    try:
        sync_profile(instance)
    except Exception:
        logger.exception("customer_club_profile_sync_failed")


@receiver(post_save, sender=get_user_model(), dispatch_uid="customer_club.sync_user")
def sync_club_user(sender, instance, **kwargs):
    from .services import sync_profile

    update_fields = kwargs.get("update_fields")
    if update_fields is not None and not ({"first_name", "last_name"} & set(update_fields)):
        # Login timestamps and password-only saves cannot change the club name.
        return
    try:
        profile = LearnerProfile.objects.filter(user=instance).first()
        if profile is not None:
            sync_profile(profile)
    except Exception:
        logger.exception("customer_club_user_sync_failed")
