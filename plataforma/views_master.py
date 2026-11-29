from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Count, OuterRef, Q, Subquery, Sum
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.views import View
from django.views.generic import DetailView, ListView, TemplateView, UpdateView

from noticias.models import Noticia
from plataforma.metrics import format_mb, storage_bytes_portal
from plataforma.models import (
    Assinatura, Cliente, ConfiguracaoMonetizacao, ConversaAjuda, EmailLog,
    Membership, Plano, Portal, WebhookEvent,
)
from plataforma.forms import PlanoMasterForm
from plataforma.permissions import is_platform_master
from plataforma.security import log_audit
from plataforma.services.acesso import usuario_do_cliente
from plataforma.services.onboarding import master_alterar_plano, master_definir_status_portal
from plataforma.services.publicidade import limpar_cache_monetizacao, resumo_rede
from plataforma.services.rede import indicadores_rede
from plataforma.services.saude import problemas_operacao
from plataforma.services.timeline import timeline_cliente


class MasterRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    login_url = reverse_lazy('entrar')
    raise_exception = False

    def handle_no_permission(self):
        if self.request.user.is_authenticated:
            raise PermissionDenied(self.get_permission_denied_message())
        return super().handle_no_permission()

    def test_func(self):
        return is_platform_master(self.request.user)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.update(contexto_shell_master(getattr(self, 'app_active', '')))
        return ctx


def contexto_shell_master(app_active=''):
    """Contexto do shell do Master (menu ativo, alertas do sino, atendimento não lido).

    Views que usam render() direto devem incluir este dicionário para o topo
    e o menu ficarem iguais em todas as páginas.
    """
    return {
        'app_active': app_active,
        'is_master_shell': True,
        'atendimento_nao_lidas': (
            ConversaAjuda.all_objects.aggregate(n=Sum('nao_lidas_master'))['n'] or 0
        ),
        'master_alertas': problemas_operacao(),
    }


class MasterHomeView(MasterRequiredMixin, TemplateView):
    template_name = 'plataforma/master/dashboard.html'
    app_active = 'home'

    def get_context_data(self, **kwargs):
        from plataforma.services.master_dashboard import dados_dashboard, portais_recentes

        ctx = super().get_context_data(**kwargs)
        painel = dados_dashboard(self.request.GET.get('periodo'))
        k = painel['kpis']
        ctx.update(painel)
        ctx.update({
            # Chaves históricas mantidas para compatibilidade.
            'total_portais': k['total_portais'],
            'portais_ativos': k['portais_ativos'],
            'portais_bloqueados': k['portais_bloqueados'],
            'total_noticias': k['noticias_total'],
            'total_membros': Membership.objects.count(),
            'total_clientes': k['clientes_ativos'],
            'assinaturas_ativas': k['assinaturas_ativas'],
            'pagamentos_pendentes': k['pagamentos_pendentes'],
            'assinaturas_atrasadas': k['assinaturas_atrasadas'],
            'clientes_bloqueados': k['clientes_bloqueados'],
            'emails_falha': k['emails_falha'],
            'webhooks_erro': k['webhooks_erro'],
            'receita_recorrente': k['mrr'],
            'problemas': ctx['master_alertas'],
            'portais': portais_recentes(),
            'rede': indicadores_rede(),
        })
        return ctx


class MasterPortaisView(MasterRequiredMixin, ListView):
    template_name = 'plataforma/master/portais.html'
    model = Portal
    context_object_name = 'portais'
    paginate_by = 20
    app_active = 'portais'

    def get_queryset(self):
        qs = Portal.objects.select_related('plano', 'cliente').annotate(
            n_noticias=Count('noticias', distinct=True),
            n_membros=Count('membros', distinct=True),
        )
        q = self.request.GET.get('q', '').strip()
        if q:
            qs = qs.filter(
                Q(nome__icontains=q) | Q(slug__icontains=q) | Q(cidade__icontains=q)
                | Q(cliente__email__icontains=q) | Q(cliente_email__icontains=q)
            )
        status = self.request.GET.get('status')
        if status:
            qs = qs.filter(status=status)
        plano = self.request.GET.get('plano', '').strip()
        if plano == 'sem':
            qs = qs.filter(plano__isnull=True)
        elif plano.isdigit():
            qs = qs.filter(plano_id=int(plano))
        estado = self.request.GET.get('estado', '').strip()
        if estado:
            qs = qs.filter(estado__iexact=estado)
        ordem = self.ORDENS.get(self.request.GET.get('ordem', ''), ('nome', 'id'))
        return qs.order_by(*ordem)

    ORDENS = {
        'nome': ('nome', 'id'),
        'recentes': ('-criado_em', '-id'),
        'noticias': ('-n_noticias', 'nome'),
        'estado': ('estado', 'cidade', 'nome'),
    }

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        por_status = dict(
            Portal.objects.values_list('status').annotate(n=Count('id')).values_list('status', 'n')
        )
        g = self.request.GET
        ctx.update({
            'contagem': {
                'total': sum(por_status.values()),
                'ativo': por_status.get(Portal.STATUS_ATIVO, 0),
                'inativo': por_status.get(Portal.STATUS_INATIVO, 0),
                'bloqueado': por_status.get(Portal.STATUS_BLOQUEADO, 0),
            },
            'planos_filtro': Plano.objects.order_by('preco_mensal', 'nome'),
            'estados_filtro': (
                Portal.objects.exclude(estado='').values_list('estado', flat=True)
                .distinct().order_by('estado')
            ),
            'ordem': g.get('ordem', '') if g.get('ordem', '') in self.ORDENS else 'nome',
            'filtrando': any(g.get(k) for k in ('q', 'status', 'plano', 'estado')),
        })
        return ctx


class MasterPortalDetailView(MasterRequiredMixin, DetailView):
    template_name = 'plataforma/master/portal_detalhe.html'
    model = Portal
    context_object_name = 'item'
    app_active = 'portais'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        p = self.object
        ctx['n_noticias'] = Noticia.all_objects.filter(portal=p).count()
        ctx['membros'] = Membership.objects.filter(portal=p).select_related('usuario')
        ctx['storage_mb'] = format_mb(storage_bytes_portal(p))
        ctx['assinatura'] = p.assinatura_atual()
        ctx['planos'] = Plano.objects.filter(ativo=True)
        from plataforma import recursos as R
        do_plano = R.recursos_do_plano(p.plano) if p.plano else set()
        extras = set(p.recursos_extras or [])
        ctx['legado'] = R.portal_e_legado(p)
        ctx['matriz_recursos'] = [
            {'recurso': r, 'no_plano': r.codigo in do_plano, 'extra': r.codigo in extras}
            for r in R.CATALOGO
        ]
        return ctx


class MasterClientesView(MasterRequiredMixin, ListView):
    template_name = 'plataforma/master/clientes.html'
    model = Cliente
    context_object_name = 'clientes'
    paginate_by = 20
    app_active = 'clientes'

    def get_queryset(self):
        ultimo = EmailLog.objects.filter(
            Q(cliente_id=OuterRef('pk')) | Q(destinatario=OuterRef('email')),
        ).order_by('-criado_em')
        qs = Cliente.objects.annotate(
            n_portais=Count('portais', distinct=True),
            ultimo_email_status=Subquery(ultimo.values('status')[:1]),
            ultimo_email_tipo=Subquery(ultimo.values('tipo')[:1]),
            ultimo_email_em=Subquery(ultimo.values('enviado_em')[:1]),
            ultimo_email_tentativas=Subquery(ultimo.values('tentativas')[:1]),
        ).order_by('nome')
        q = self.request.GET.get('q', '').strip()
        if q:
            qs = qs.filter(Q(nome__icontains=q) | Q(email__icontains=q) | Q(telefone__icontains=q))
        status = self.request.GET.get('status')
        if status:
            qs = qs.filter(status=status)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        por_status = dict(
            Cliente.objects.values_list('status').annotate(n=Count('id')).values_list('status', 'n')
        )
        ctx['contagem'] = {
            'total': sum(por_status.values()),
            'ativo': por_status.get(Cliente.STATUS_ATIVO, 0),
            'inativo': por_status.get(Cliente.STATUS_INATIVO, 0),
            'sem_portal': Cliente.objects.filter(portais__isnull=True).count(),
            'email_falha': (
                EmailLog.objects.filter(
                    cliente__isnull=False,
                    status__in=[EmailLog.STATUS_FALHOU, EmailLog.STATUS_NAO_CONFIGURADO],
                ).values('cliente_id').distinct().count()
            ),
        }
        return ctx


class MasterClienteDetailView(MasterRequiredMixin, DetailView):
    template_name = 'plataforma/master/cliente_detalhe.html'
    model = Cliente
    context_object_name = 'item'
    app_active = 'clientes'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['portais'] = self.object.portais.select_related('plano')
        ctx['assinaturas'] = self.object.assinaturas.select_related('portal', 'plano')
        ctx['usuario'] = usuario_do_cliente(self.object)
        ctx['ultimo_email'] = self.object.emails.order_by('-criado_em').first()
        ctx['tentativas_acesso'] = self.object.emails.filter(
            tipo__in=[EmailLog.TIPO_ONBOARDING, EmailLog.TIPO_REENVIO],
        ).count()
        ctx['timeline'] = timeline_cliente(self.object)
        return ctx


class MasterAssinaturasView(MasterRequiredMixin, ListView):
    template_name = 'plataforma/master/assinaturas.html'
    model = Assinatura
    context_object_name = 'assinaturas'
    paginate_by = 20
    app_active = 'assinaturas'

    def get_queryset(self):
        qs = Assinatura.objects.select_related('cliente', 'portal', 'plano')
        status = self.request.GET.get('status')
        if status:
            qs = qs.filter(status=status)
        q = self.request.GET.get('q', '').strip()
        if q:
            qs = qs.filter(
                Q(cliente__email__icontains=q)
                | Q(cliente__nome__icontains=q)
                | Q(portal__slug__icontains=q)
                | Q(kiwify_order_id__icontains=q)
                | Q(kiwify_subscription_id__icontains=q)
            )
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        por_status = dict(
            Assinatura.objects.values_list('status').annotate(n=Count('id')).values_list('status', 'n')
        )
        ativas = Assinatura.objects.filter(status=Assinatura.STATUS_ATIVA)
        ctx['contagem'] = {
            'total': sum(por_status.values()),
            'ativa': por_status.get(Assinatura.STATUS_ATIVA, 0),
            'pendente': por_status.get(Assinatura.STATUS_PENDENTE, 0) + por_status.get(Assinatura.STATUS_AGUARDANDO, 0),
            'atrasada': por_status.get(Assinatura.STATUS_ATRASADA, 0),
            'encerrada': por_status.get(Assinatura.STATUS_CANCELADA, 0) + por_status.get(Assinatura.STATUS_BLOQUEADA, 0),
            'mrr': ativas.aggregate(t=Sum('plano__preco_mensal'))['t'] or 0,
            'pagas': ativas.filter(plano__preco_mensal__gt=0).count(),
        }
        return ctx


class MasterPlanosView(MasterRequiredMixin, ListView):
    template_name = 'plataforma/master/planos.html'
    model = Plano
    context_object_name = 'planos'
    app_active = 'planos'

    def get_context_data(self, **kwargs):
        from plataforma import recursos as R
        ctx = super().get_context_data(**kwargs)
        planos = list(ctx['planos'])
        ctx['matriz'] = [
            {'recurso': r, 'planos': [r.codigo in R.recursos_do_plano(p) for p in planos]}
            for r in R.CATALOGO
        ]
        ctx['portais_por_plano'] = dict(
            Portal.objects.values_list('plano_id').annotate(n=Count('id')).values_list('plano_id', 'n')
        )
        for p in planos:
            p.n_portais = ctx['portais_por_plano'].get(p.pk, 0)
        ctx['planos'] = planos
        ctx['portais_legado'] = Portal.objects.filter(Q(plano__isnull=True) | Q(plano__codigo__in=R.CODIGOS_LEGADO)).count()
        from plataforma.services.vitrine import oferta_gratuita, prontidao_kiwify
        ctx['kiwify'] = prontidao_kiwify()
        ctx['oferta_gratuita'] = oferta_gratuita()
        ctx['webhook_url'] = self.request.build_absolute_uri(str(reverse_lazy('webhook_kiwify')))
        return ctx


class MasterPlanoUpdateView(MasterRequiredMixin, UpdateView):
    template_name = 'plataforma/master/plano_form.html'
    model = Plano
    form_class = PlanoMasterForm
    success_url = reverse_lazy('master_planos')
    app_active = 'planos'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['page_title'] = f'Plano {self.object.nome}'
        return ctx

    def form_valid(self, form):
        log_audit(
            self.request, 'plano_alterar', objeto='Plano', objeto_id=self.object.pk,
            detalhes={'codigo': self.object.codigo},
        )
        messages.success(self.request, 'Plano atualizado.')
        return super().form_valid(form)


class MasterMonetizacaoView(MasterRequiredMixin, UpdateView):
    template_name = 'plataforma/master/monetizacao.html'
    model = ConfiguracaoMonetizacao
    fields = [
        'ativa', 'provedor', 'publisher_id', 'codigo_script',
        'publicidade_gratuito', 'publicidade_pago',
    ]
    success_url = reverse_lazy('master_monetizacao')
    app_active = 'monetizacao'

    def get_object(self, queryset=None):
        return ConfiguracaoMonetizacao.obter()

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.update(resumo_rede())
        ctx['posicoes_conhecidas'] = ConfiguracaoMonetizacao.POSICOES
        return ctx

    def form_valid(self, form):
        posicoes = self.request.POST.getlist('posicoes')
        permitidas = [p for p in posicoes if p in ConfiguracaoMonetizacao.POSICOES]
        form.instance.posicoes = permitidas
        messages.success(self.request, 'Monetização atualizada.')
        log_audit(self.request, 'monetizacao_alterar', objeto='ConfiguracaoMonetizacao', objeto_id=1)
        response = super().form_valid(form)
        limpar_cache_monetizacao()
        return response


class MasterPortalAcaoView(MasterRequiredMixin, View):
    def post(self, request, pk):
        portal = get_object_or_404(Portal, pk=pk)
        acao = request.POST.get('acao')
        if acao in {'ativar', 'reativar'}:
            master_definir_status_portal(portal, True, request=request)
            messages.success(request, f'{portal.nome} está ativo. O conteúdo foi preservado.')
        elif acao == 'bloquear':
            master_definir_status_portal(portal, False, request=request)
            messages.warning(request, f'{portal.nome} bloqueado. Nada foi apagado.')
        elif acao == 'plano':
            plano = get_object_or_404(Plano, pk=request.POST.get('plano_id'))
            master_alterar_plano(portal, plano, request=request)
            messages.success(request, f'Plano de {portal.nome} agora é {plano.nome}.')
        elif acao == 'publicidade':
            modo = request.POST.get('publicidade_modo', '')
            permitidos = {item[0] for item in Portal.PUBLICIDADE_MODO_CHOICES}
            if modo not in permitidos:
                messages.error(request, 'Modo de publicidade inválido.')
            else:
                portal.publicidade_modo = modo
                portal.save(update_fields=['publicidade_modo'])
                limpar_cache_monetizacao()
                messages.success(request, 'Publicidade deste portal atualizada.')
        elif acao == 'recursos':
            from plataforma.recursos import recursos_validos
            antes = list(portal.recursos_extras or [])
            portal.recursos_extras = recursos_validos(request.POST.getlist('recursos_extras'))
            portal.save(update_fields=['recursos_extras'])
            log_audit(
                request, 'portal_recursos', objeto='Portal', objeto_id=portal.pk,
                detalhes={'antes': antes, 'depois': portal.recursos_extras},
            )
            messages.success(request, 'Recursos extras deste portal atualizados.')
        elif acao == 'dominio':
            from plataforma.urls_portal import _host_de_custom_domain
            dominio = _host_de_custom_domain(request.POST.get('custom_domain', ''))
            if dominio and Portal.objects.exclude(pk=portal.pk).filter(custom_domain__iexact=dominio).exists():
                messages.error(request, 'Este domínio já está em uso por outro portal.')
            else:
                antes = portal.custom_domain
                portal.custom_domain = dominio
                portal.save(update_fields=['custom_domain'])
                log_audit(
                    request, 'portal_dominio', objeto='Portal', objeto_id=portal.pk,
                    detalhes={'antes': antes, 'depois': dominio},
                )
                messages.success(request, 'Domínio atualizado.' if dominio else 'Domínio próprio removido.')
        else:
            messages.error(request, 'Ação inválida.')
        return redirect('master_portal', pk=portal.pk)
