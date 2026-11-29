from django.contrib import messages
from django.http import Http404, HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views import View

from plataforma.forms_campanha import CampanhaLocalForm, PreferenciaAnuncioForm
from plataforma.models_campanha import CampanhaLocal, PreferenciaAnuncio
from plataforma.security import log_audit
from plataforma.services.campanha import registrar_clique
from plataforma.views_master import MasterRequiredMixin, contexto_shell_master


class MasterCampanhasView(MasterRequiredMixin, View):
    app_active = 'campanhas'

    def get(self, request):
        return render(request, 'plataforma/master/campanhas.html', self._ctx(request))

    def post(self, request):
        campanha = get_object_or_404(CampanhaLocal, pk=request.POST.get('campanha') or 0)
        acao = request.POST.get('acao')
        if acao == 'aprovar':
            campanha.status = CampanhaLocal.STATUS_APROVADA
            campanha.decidido_por = request.user
            campanha.motivo = ''
            campanha.save(update_fields=['status', 'decidido_por', 'motivo', 'atualizado_em'])
            messages.success(request, 'Campanha aprovada. Ela entra no ar no período informado.')
        elif acao == 'recusar':
            campanha.status = CampanhaLocal.STATUS_RECUSADA
            campanha.decidido_por = request.user
            campanha.motivo = (request.POST.get('motivo') or 'Recusada no Master.')[:200]
            campanha.save(update_fields=['status', 'decidido_por', 'motivo', 'atualizado_em'])
            messages.success(request, 'Campanha recusada.')
        elif acao == 'encerrar':
            campanha.status = CampanhaLocal.STATUS_ENCERRADA
            campanha.decidido_por = request.user
            campanha.save(update_fields=['status', 'decidido_por', 'atualizado_em'])
            messages.success(request, 'Campanha encerrada.')
        else:
            messages.error(request, 'Ação não reconhecida.')
        log_audit(request, f'campanha_{acao}', objeto='CampanhaLocal', objeto_id=campanha.pk)
        return redirect('master_campanhas')

    def _ctx(self, request):
        from django.db.models import Count, Sum

        todas = CampanhaLocal.objects.select_related('portal', 'criado_por')
        status = (request.GET.get('status') or '').strip()
        validos = {codigo for codigo, _ in CampanhaLocal.STATUS_CHOICES}
        campanhas = todas.filter(status=status) if status in validos else todas
        por_status = dict(
            CampanhaLocal.objects.values_list('status').annotate(n=Count('id')).values_list('status', 'n')
        )
        totais = CampanhaLocal.objects.aggregate(impressoes=Sum('impressoes'), cliques=Sum('cliques'))
        return {
            'campanhas': campanhas,
            'filtro_status': status if status in validos else '',
            'status_choices': CampanhaLocal.STATUS_CHOICES,
            'contagem': {
                'total': sum(por_status.values()),
                'analise': por_status.get(CampanhaLocal.STATUS_ANALISE, 0),
                'aprovada': por_status.get(CampanhaLocal.STATUS_APROVADA, 0),
                'impressoes': totais['impressoes'] or 0,
                'cliques': totais['cliques'] or 0,
            },
            **contexto_shell_master('campanhas'),
        }


class CampanhaIrView(View):
    """Clique próprio. Não envia o visitante se a campanha não está aprovada e vigente."""

    def get(self, request, pk):
        campanha = CampanhaLocal.objects.filter(pk=pk).select_related('portal').first()
        portal = getattr(request, 'portal', None)
        hoje = timezone.localdate()
        if (
            campanha is None
            or portal is None
            or campanha.portal_id != portal.pk
            or campanha.status != CampanhaLocal.STATUS_APROVADA
            or campanha.inicio > hoje
            or campanha.fim < hoje
        ):
            raise Http404()
        destino = campanha.url_destino
        if not destino.startswith(('https://', 'http://')):
            raise Http404()
        registrar_clique(request, campanha)
        return HttpResponseRedirect(destino)


def contexto_publicidade(portal):
    preferencia = PreferenciaAnuncio.objects.filter(portal=portal).first()
    if preferencia is None:
        preferencia = PreferenciaAnuncio(portal=portal)
    return {
        'form_preferencia': PreferenciaAnuncioForm(instance=preferencia),
        'form_campanha': CampanhaLocalForm(),
        'campanhas_locais': CampanhaLocal.objects.filter(portal=portal),
    }


def salvar_publicidade_portal(request):
    acao = request.POST.get('acao')
    if acao == 'posicoes':
        preferencia, _criada = PreferenciaAnuncio.objects.get_or_create(portal=request.portal)
        form = PreferenciaAnuncioForm(request.POST, instance=preferencia)
        if form.is_valid():
            form.save()
            messages.success(request, 'Posições deste portal atualizadas.')
            log_audit(request, 'anuncio_posicoes', objeto='Portal', objeto_id=request.portal.pk)
        else:
            messages.error(request, 'Não foi possível salvar as posições.')
        return redirect('app_publicidade')
    if acao == 'campanha':
        form = CampanhaLocalForm(request.POST, request.FILES)
        if form.is_valid():
            campanha = form.save(commit=False)
            campanha.portal = request.portal
            campanha.criado_por = request.user
            campanha.status = CampanhaLocal.STATUS_ANALISE
            campanha.save()
            messages.success(request, 'Campanha enviada para análise do Master. Ela ainda não aparece no site.')
            log_audit(request, 'campanha_enviar', objeto='CampanhaLocal', objeto_id=campanha.pk)
        else:
            messages.error(request, 'Revise os dados da campanha.')
            request._form_campanha_invalido = form
        return redirect('app_publicidade')
    messages.error(request, 'Ação não reconhecida.')
    return redirect('app_publicidade')
