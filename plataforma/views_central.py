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
        elif acao == 'imagem':
            ok, msg = self._anexar_imagem(request, materia)
        else:
            ok, msg = False, 'Ação não reconhecida.'
        (messages.success if ok else messages.error)(request, msg)
        if acao in ('aprovar', 'rejeitar', 'publicar', 'imagem'):
            log_audit(request, f'motor_{acao}', objeto='MateriaMotor', objeto_id=materia.pk)
        return redirect(f"{request.path}?ver={request.POST.get('ver', 'pendentes')}")

    @staticmethod
    def _anexar_imagem(request, materia):
        """O Master escolhe a imagem (com crédito e descrição); o motor nunca anexa sozinho."""
        arquivo = request.FILES.get('imagem')
        credito = request.POST.get('credito_imagem', '').strip()[:160]
        alt = request.POST.get('imagem_alt', '').strip()[:180]
        if not arquivo:
            return False, 'Escolha um arquivo de imagem.'
        if arquivo.content_type not in ('image/jpeg', 'image/png', 'image/webp'):
            return False, 'Use imagem JPG, PNG ou WEBP.'
        if arquivo.size > 5 * 1024 * 1024:
            return False, 'A imagem passa de 5 MB.'
        if not credito:
            return False, 'Informe o crédito/fonte da imagem (direitos de uso).'
        central = materia.central
        central.imagem = arquivo
        central.credito_imagem = credito
        central.imagem_alt = alt or central.titulo[:180]
        central.save()
        if central.status == 'publicada':
            from plataforma.services.rede import atualizar_copias_nao_editadas
            atualizar_copias_nao_editadas(central)
        return True, 'Imagem anexada' + (' e atualizada no portal.' if central.status == 'publicada' else '.')
