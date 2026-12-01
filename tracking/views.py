import csv
from functools import wraps
from uuid import uuid4

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Prefetch, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from kombu.exceptions import OperationalError

from .importer import MAX_BYTES, import_csv
from .models import Delivery, Sample
from .tasks import check_manifest


def staff_required(view):
    @login_required
    @wraps(view)
    def protected(request, *args, **kwargs):
        if not request.user.is_staff:
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return protected


@staff_required
def dashboard(request):
    query = request.GET.get("q", "").strip()
    samples = Sample.objects.order_by("legacy_id")
    deliveries = Delivery.objects.select_related("run").order_by("run__completed_on", "pk")
    if query:
        samples = samples.filter(Q(legacy_id__icontains=query) |
                                 Q(deliveries__run__legacy_id__icontains=query)).distinct()
        deliveries = deliveries.filter(Q(sample__legacy_id__icontains=query) | Q(run__legacy_id__icontains=query))
    samples = samples.prefetch_related(Prefetch("deliveries", queryset=deliveries))
    return render(request, "tracking/dashboard.html", {"samples": samples, "query": query})


@staff_required
def trace(request, legacy_id):
    sample = get_object_or_404(Sample, legacy_id=legacy_id)
    deliveries = sample.deliveries.select_related("run", "delivered_by").order_by("run__completed_on", "pk")
    return render(request, "tracking/trace.html", {"sample": sample, "deliveries": deliveries})


@staff_required
@require_POST
def upload(request):
    file = request.FILES.get("file")
    try:
        if not file:
            raise ValueError("Choose a CSV file.")
        result = import_csv(file.read(MAX_BYTES + 1))
        messages.success(request, result)
    except (ValueError, csv.Error) as exc:
        messages.error(request, f"Import rolled back. {exc}")
    return redirect("dashboard")


@staff_required
@require_POST
def check(request, pk):
    delivery = get_object_or_404(Delivery.objects.select_related("sample"), pk=pk)
    ticket = uuid4()
    active = Delivery.objects.filter(pk=pk).exclude(state__in=["verified", "delivered"])
    if active.update(state="queued", check_id=ticket, note="", attempts=0):
        try:
            check_manifest.apply_async(args=[pk], task_id=str(ticket), retry=False)
        except OperationalError:
            active.filter(check_id=ticket, state="queued").update(
                state="blocked", note="Queue unavailable. Start the worker and broker, then check again.")
    return redirect("trace", legacy_id=delivery.sample.legacy_id)


@staff_required
@require_POST
def release(request, pk):
    delivery = get_object_or_404(Delivery.objects.select_related("sample"), pk=pk)
    changed = Delivery.objects.filter(pk=pk, state="verified").update(
        state="delivered", delivered_at=timezone.now(), delivered_by=request.user)
    if not changed:
        messages.info(request, "Handoff requires a verified, undelivered manifest.")
    return redirect("trace", legacy_id=delivery.sample.legacy_id)
