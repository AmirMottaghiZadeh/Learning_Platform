from django.apps import AppConfig


class CustomerClubConfig(AppConfig):
    name = "apps.customer_club"
    label = "customer_club"

    def ready(self):
        from . import signals  # noqa: F401
