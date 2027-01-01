from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import render
from django.utils.translation import gettext_lazy as _

from inventory.services import dashboard_counts


def healthz(request):
    return HttpResponse("ok", content_type="text/plain")


# Tiles that answer "what needs action today?". Counts arrive with the stock models (step 2 and 3).
DASHBOARD_TILES = [
    ("expiring", _("Expiring in 30 days"), "warn"),
    ("expired", _("Expired in stock"), "danger"),
    ("low", _("Below minimum"), "warn"),
    ("open", _("Open reagents due for discard"), "warn"),
    ("equipment", _("Equipment due or overdue"), "info"),
]


@login_required
def dashboard(request):
    counts = dashboard_counts()
    tiles = [{"key": k, "label": label, "tone": tone, "value": counts.get(k)} for k, label, tone in DASHBOARD_TILES]
    return render(request, "core/dashboard.html", {"tiles": tiles})
