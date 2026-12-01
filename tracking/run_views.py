from django.shortcuts import get_object_or_404, render

from .models import Run
from .views import staff_required


@staff_required
def run_detail(request, legacy_id):
    run = get_object_or_404(Run, legacy_id=legacy_id)
    deliveries = run.deliveries.select_related('sample', 'run').order_by('sample__legacy_id')
    return render(request, 'tracking/run.html', {'run': run, 'deliveries': deliveries})
