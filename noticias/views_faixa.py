from django.http import Http404, JsonResponse
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_GET

from .faixa import itens_faixa


@require_GET
@cache_control(public=True, max_age=60)
def faixa_json(request):
    """Manchetes da faixa do portal do Host. Sem portal (host da plataforma): 404."""
    portal = getattr(request, 'portal', None)
    if portal is None or getattr(request, 'portal_from_compat_fallback', False):
        raise Http404()
    return JsonResponse({'itens': itens_faixa(portal)})
