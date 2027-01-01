"""Helpers for the Locust load-test accounts.

Load-test accounts are named `<LOADTEST_USER_PREFIX><number>` (for example
`loadtest_1`) and are the only accounts the fake provider path recognises.
They are operational fixtures, not learners, so the admin panels hide them
from user lists, counts and search-credit reports.
"""

from django.conf import settings
from django.db.models import Q


def prefix():
    return getattr(settings, "LOADTEST_USER_PREFIX", "loadtest_") or ""


def is_loadtest_username(username):
    value = prefix()
    return bool(value and username) and str(username).startswith(value)


def exclude_loadtest_users(queryset):
    value = prefix()
    if not value:
        return queryset
    return queryset.exclude(username__startswith=value)


def not_loadtest_q(field="username"):
    """A Q condition keeping rows whose `field` is not a load-test username."""
    value = prefix()
    return ~Q(**{f"{field}__startswith": value}) if value else Q()
