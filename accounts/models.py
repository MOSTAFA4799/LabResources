from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils.translation import gettext_lazy as _


class User(AbstractUser):
    """Lab staff account. The role decides what the person may do in LabStock."""

    class Role(models.TextChoices):
        ADMIN = "admin", _("Administrator")
        TECHNICIAN = "technician", _("Technician")
        VIEWER = "viewer", _("Viewer")

    role = models.CharField(_("role"), max_length=12, choices=Role.choices, default=Role.VIEWER)

    @property
    def can_edit_stock(self):
        return self.is_active and (self.is_superuser or self.role in (self.Role.ADMIN, self.Role.TECHNICIAN))
