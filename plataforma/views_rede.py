from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.views.generic import CreateView, ListView, UpdateView

from plataforma.forms_rede import NoticiaRedeForm, SelecaoDestinoForm
from plataforma.models import AuditLog
from plataforma.models_rede import DistribuicaoNoticia, NoticiaCentral
from plataforma.security import log_audit
from plataforma.services.rede import (
    atualizar_copias_nao_editadas,
    destinos_da_noticia,
    distribuir,
    indicadores_rede,
    LIMITE_DISTRIBUICAO_WEB,
    portais_elegiveis,
    reenviar_distribuicao,
    retirar_copias_nao_editadas,
    retomar_falhas,
)
from plataforma.views_master import MasterRequiredMixin


class MasterRedeListView(MasterRequiredMixin, ListView):
    template_name = 'plataforma/master/rede_lista.html'
    context_object_name = 'noticias'
    paginate_by = 20
    app_active = 'rede'

    def get_queryset(self):
        qs = NoticiaCentral.objects.select_related('criado_por')
        q = self.request.GET.get('q', '').strip()
        if q:
            qs = qs.filter(titulo__icontains=q)
        categoria = self.request.GET.get('categoria', '').strip()
        if categoria:
            qs = qs.filter(categoria_nome__icontains=categoria)
        estado = self.request.GET.get('estado', '').strip()
        if estado:
            qs = qs.filter(estado__iexact=estado)
        cidade = self.request.GET.get('cidade', '').strip()
        if cidade:
            qs = qs.filter(cidade__icontains=cidade)
        status = self.request.GET.get('status', '').strip()
        if status:
            qs = qs.filter(status=status)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.update(indicadores_rede())
        ctx['status_choices'] = NoticiaCentral.STATUS_CHOICES
        return ctx


class MasterRedeCreateView(MasterRequiredMixin, CreateView):
    template_name = 'plataforma/master/rede_form.html'
    form_class = NoticiaRedeForm
    app_active = 'rede'

    def form_valid(self, form):
        form.instance.criado_por = self.request.user
        response = super().form_valid(form)
        log_audit(
            self.request, 'rede_criar', objeto='NoticiaCentral', objeto_id=self.object.pk,
        )
        messages.success(self.request, 'Notícia da rede salva.')
        return response

    def get_success_url(self):
        return reverse('master_rede_detalhe', args=[self.object.pk])


class MasterRedeUpdateView(MasterRequiredMixin, UpdateView):
    template_name = 'plataforma/master/rede_form.html'
    form_class = NoticiaRedeForm
    model = NoticiaCentral
    app_active = 'rede'

    def form_valid(self, form):
        response = super().form_valid(form)
        log_audit(
            self.request, 'rede_editar', objeto='NoticiaCentral', objeto_id=self.object.pk,
        )
        messages.success(self.request, 'Notícia da rede atualizada. Cópias já enviadas não mudam sozinhas.')
        return response

    def get_success_url(self):
        return reverse('master_rede_detalhe', args=[self.object.pk])


class MasterRedePreviaView(MasterRequiredMixin, View):
    app_active = 'rede'

    def get(self, request, pk):
        noticia = get_object_or_404(NoticiaCentral, pk=pk)
        destinos, aviso = destinos_da_noticia(noticia)
        return render(request, 'plataforma/master/rede_previa.html', {
            'noticia': noticia,
            'destinos': destinos,
            'aviso_destinos': aviso,
            'app_active': 'rede',
            'is_master_shell': True,
        })


class MasterRedeDetailView(MasterRequiredMixin, View):
    app_active = 'rede'

    def get(self, request, pk):
        return render(request, 'plataforma/master/rede_detalhe.html', self._contexto(request, pk))

    def post(self, request, pk):
        noticia = get_object_or_404(NoticiaCentral, pk=pk)
        acao = request.POST.get('acao', '')
        if acao in ('conferir', 'publicar', 'agendar'):
            return self._selecionar(request, noticia)
        if acao == 'atualizar':
            atualizadas, preservadas = atualizar_copias_nao_editadas(noticia)
            messages.success(
                request,
                f'Cópias atualizadas: {atualizadas}. Cópias preservadas porque foram editadas no portal: {preservadas}.',
            )
        elif acao == 'retirar':
            retiradas, preservadas = retirar_copias_nao_editadas(noticia)
            messages.success(
                request,
                f'Cópias retiradas: {retiradas}. Cópias editadas no portal foram mantidas: {preservadas}.',
            )
        elif acao == 'arquivar':
            noticia.status = NoticiaCentral.STATUS_ARQUIVADA
            noticia.save(update_fields=['status', 'atualizado_em'])
            messages.success(request, 'Notícia arquivada. As cópias que já estão nos portais continuam no ar.')
        elif acao == 'retomar':
            dist_id, invalido = _id_distribuicao(request.POST.get('distribuicao'))
            if invalido or (
                dist_id and not noticia.distribuicoes.filter(pk=dist_id).exists()
            ):
                messages.error(request, 'Essa distribuição não pertence a esta notícia.')
            else:
                retomar_falhas(noticia, dist_id)
                messages.success(request, 'Tentativa refeita para as distribuições com falha.')
        elif acao == 'reenviar':
            dist_id, invalido = _id_distribuicao(request.POST.get('distribuicao'))
            dist = None if invalido or not dist_id else reenviar_distribuicao(noticia, dist_id)
            if dist is None:
                messages.error(request, 'Essa distribuição não pode ser reenviada.')
            elif dist.status == DistribuicaoNoticia.STATUS_PUBLICADO:
                messages.success(request, 'Cópia enviada de novo para este portal.')
            else:
                messages.error(request, dist.erro or 'O reenvio não foi concluído.')
        else:
            messages.error(request, 'Ação não reconhecida.')
        log_audit(request, f'rede_{acao}', objeto='NoticiaCentral', objeto_id=noticia.pk)
        return redirect('master_rede_detalhe', pk=noticia.pk)

    def _selecionar(self, request, noticia):
        form = SelecaoDestinoForm(request.POST, noticia=noticia)
        if noticia.status == NoticiaCentral.STATUS_RASCUNHO and request.POST.get('acao') != 'conferir':
            messages.error(request, 'Envie a notícia para revisão antes de distribuir.')
            return redirect('master_rede_detalhe', pk=noticia.pk)
        if noticia.status == NoticiaCentral.STATUS_ARQUIVADA and request.POST.get('acao') != 'conferir':
            messages.error(request, 'Notícia arquivada. Edite e envie para revisão antes de distribuir de novo.')
            return redirect('master_rede_detalhe', pk=noticia.pk)
        if not form.is_valid():
            ctx = self._contexto(request, noticia.pk, form)
            return render(request, 'plataforma/master/rede_detalhe.html', ctx)
        self._gravar_selecao(noticia, form.cleaned_data)
        destinos, aviso = destinos_da_noticia(noticia)
        acao = request.POST.get('acao')
        if acao == 'conferir':
            if aviso:
                messages.warning(request, aviso)
            else:
                messages.success(request, f'{destinos.count()} portais serão alcançados.')
            return redirect('master_rede_detalhe', pk=noticia.pk)
        if aviso or not destinos.exists():
            noticia.ultimo_erro = aviso or 'Nenhum portal elegível.'
            noticia.save(update_fields=['ultimo_erro', 'atualizado_em'])
            messages.error(request, noticia.ultimo_erro)
            return redirect('master_rede_detalhe', pk=noticia.pk)
        if acao == 'agendar':
            noticia.status = NoticiaCentral.STATUS_AGENDADA
            noticia.agendado_para = form.cleaned_data['agendado_para']
            noticia.ultimo_erro = ''
            noticia.save(update_fields=['status', 'agendado_para', 'ultimo_erro', 'atualizado_em'])
            messages.success(
                request,
                'Horário guardado. A saída depende do comando publicar_rede_agendada, ou use Publicar agora.',
            )
            log_audit(request, 'rede_agendar', objeto='NoticiaCentral', objeto_id=noticia.pk)
            return redirect('master_rede_detalhe', pk=noticia.pk)
        resultados, adiados = distribuir(
            noticia, destinos, limite=LIMITE_DISTRIBUICAO_WEB,
        )
        ok = sum(1 for item in resultados if item.status == DistribuicaoNoticia.STATUS_PUBLICADO)
        falhas = sum(1 for item in resultados if item.status == DistribuicaoNoticia.STATUS_FALHOU)
        if ok:
            noticia.status = NoticiaCentral.STATUS_PUBLICADA
            noticia.publicado_em = timezone.now()
            noticia.revisado_por = request.user
            noticia.ultimo_erro = ''
            noticia.agendado_para = None
            noticia.save(update_fields=[
                'status', 'publicado_em', 'revisado_por', 'ultimo_erro',
                'agendado_para', 'atualizado_em',
            ])
            if ok == 1:
                messages.success(request, 'Notícia distribuída para 1 portal.')
            else:
                messages.success(request, f'Notícia distribuída para {ok} portais.')
            if falhas:
                messages.warning(request, f'{falhas} portais falharam. O erro está na lista de entregas.')
            if adiados:
                messages.warning(
                    request,
                    f'{adiados} portais ficaram pendentes para não alongar esta página. '
                    'Rode: py -3 manage.py distribuir_rede_pendente',
                )
        else:
            noticia.ultimo_erro = 'Nenhuma entrega foi concluída. Veja o erro de cada portal e tente de novo.'
            noticia.save(update_fields=['ultimo_erro', 'atualizado_em'])
            messages.error(request, noticia.ultimo_erro)
        log_audit(request, 'rede_publicar', objeto='NoticiaCentral', objeto_id=noticia.pk)
        return redirect('master_rede_detalhe', pk=noticia.pk)

    def _gravar_selecao(self, noticia, dados):
        noticia.modo_destino = dados['modo_destino']
        noticia.filtro_cidade = (dados.get('filtro_cidade') or '').strip()
        noticia.filtro_estado = dados.get('filtro_estado') or ''
        noticia.filtro_regiao = (dados.get('filtro_regiao') or '').strip()
        noticia.confirmar_fora = bool(dados.get('confirmar_fora'))
        noticia.save(update_fields=[
            'modo_destino', 'filtro_cidade', 'filtro_estado', 'filtro_regiao',
            'confirmar_fora', 'atualizado_em',
        ])
        ids = [int(pk) for pk in dados.get('portais') or []]
        validos = portais_elegiveis().filter(pk__in=ids)
        noticia.portais_destino.set(validos)

    def _contexto(self, request, pk, form=None):
        noticia = get_object_or_404(
            NoticiaCentral.objects.select_related('criado_por', 'revisado_por'),
            pk=pk,
        )
        destinos, aviso = destinos_da_noticia(noticia)
        if form is None:
            form = SelecaoDestinoForm(noticia=noticia)
        return {
            'noticia': noticia,
            'form': form,
            'destinos': destinos,
            'total_destinos': destinos.count(),
            'aviso_destinos': aviso,
            'distribuicoes': noticia.distribuicoes.select_related('portal', 'noticia'),
            'elegiveis': portais_elegiveis().order_by('nome'),
            'app_active': 'rede',
            'is_master_shell': True,
            'pode_distribuir': noticia.status in (
                NoticiaCentral.STATUS_REVISAO,
                NoticiaCentral.STATUS_AGENDADA,
                NoticiaCentral.STATUS_PUBLICADA,
            ),
            'status_publicado': DistribuicaoNoticia.STATUS_PUBLICADO,
            'status_falhou': DistribuicaoNoticia.STATUS_FALHOU,
            'status_excluida': DistribuicaoNoticia.STATUS_EXCLUIDA,
            'status_retirada': DistribuicaoNoticia.STATUS_RETIRADA,
            'historico': AuditLog.objects.filter(
                objeto='NoticiaCentral', objeto_id=str(noticia.pk),
            ).select_related('usuario')[:12],
        }


def _id_distribuicao(valor):
    """Converte o id enviado pelo navegador. Texto inválido não vira consulta ao banco."""
    if not valor:
        return None, False
    try:
        return int(valor), False
    except (TypeError, ValueError):
        return None, True
