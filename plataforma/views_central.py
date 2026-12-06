from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect
from django.views.generic import TemplateView

from plataforma.models_motor import MateriaMotor
from plataforma.security import log_audit
from plataforma.services import producao_editorial as prod
from plataforma.views_master import MasterRequiredMixin


class MasterCentralView(MasterRequiredMixin, TemplateView):
    """Central de Publicação: matérias do motor por estado, para visualizar, editar, aprovar, rejeitar e publicar."""

    template_name = 'plataforma/master/central.html'
    app_active = 'central'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        filtro, grupos, contagens = prod.central_por_estado(self.request.GET.get('ver', 'pendentes'))
        ctx.update({'filtro': filtro, 'grupos': grupos, 'contagens': contagens})
        return ctx

    def post(self, request, *args, **kwargs):
        materia = get_object_or_404(MateriaMotor.objects.select_related('central'), pk=request.POST.get('materia', 0) or 0)
        acao = request.POST.get('acao', '')
        if acao == 'aprovar':
            ok, msg = prod.aprovar(materia, request.user, fonte_conferida=request.POST.get('fonte_conferida') == '1')
        elif acao == 'rejeitar':
            ok, msg = prod.rejeitar(materia, request.user, request.POST.get('motivo', '').strip())
        elif acao == 'publicar':
            ok, msg = prod.publicar(materia, request.user)
        else:
            ok, msg = False, 'Ação não reconhecida.'
        (messages.success if ok else messages.error)(request, msg)
        if acao in ('aprovar', 'rejeitar', 'publicar'):
            log_audit(request, f'motor_{acao}', objeto='MateriaMotor', objeto_id=materia.pk)
        return redirect(f"{request.path}?ver={request.POST.get('ver', 'pendentes')}")
