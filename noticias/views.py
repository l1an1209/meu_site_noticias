from django.views.generic import ListView, DetailView, CreateView
from django.views import View
from django.shortcuts import get_object_or_404, redirect
from django.db.models import Count, F, Prefetch, Q
from django.core.cache import cache
from django.urls import reverse_lazy
from django.contrib import messages
from .models import Noticia, Categoria, Contribuicao, Curtida, Comentario, NoticiaImagem
from .forms import ContribuicaoForm, ComentarioForm
from .utils import cache_key_portal, limpar_cache_portal
from .utils_noticia import criar_noticia_de_contribuicao, anexar_fotos_envio
from .mixins import PortalRoleRequiredMixin
from plataforma.permissions import PAPEIS_MODERACAO, is_platform_master


def _cache_do_portal(portal, nome, builder):
    """Lista da home do jornal. A chave inclui o id do portal."""
    chave = cache_key_portal(nome, portal)
    valor = cache.get(chave)
    if valor is None:
        valor = builder()
        cache.set(chave, valor, 300)
    return valor


def _publicas():
    """Notícias visíveis no site. Despublicadas ficam só no painel."""
    return Noticia.objects.filter(publicada=True)


def _lista_categorias():
    return list(
        Categoria.objects.annotate(
            num_noticias=Count('noticias', filter=Q(noticias__publicada=True))
        ).order_by('nome')
    )


def _lista_populares():
    return list(_publicas().order_by('-visualizacoes')[:5])


def _lista_destaques():
    candidatas = list(
        _publicas().filter(destaque=True).prefetch_related('fotos').order_by('-data_publicacao')[:15]
    )
    ids = [n.id for n in candidatas]
    candidatas += list(
        _publicas().exclude(id__in=ids).prefetch_related('fotos').order_by('-data_publicacao')[:15]
    )
    # Notícia com foto vem primeiro nas manchetes (sem foto vira um bloco de cor na capa).
    # A ordenação é estável: dentro de cada grupo, mantém destaque e data.
    candidatas.sort(key=lambda n: not (n.imagem or any(f.imagem for f in n.fotos.all())))
    return candidatas[:5]


def _qs_noticias():
    return (
        _publicas().select_related('categoria')
        .prefetch_related(
            Prefetch('fotos', queryset=NoticiaImagem.objects.order_by('ordem', 'id')),
        )
        .annotate(
            _curtidas_count=Count('curtidas', distinct=True),
            _comentarios_count=Count(
                'comentarios', filter=Q(comentarios__ativo=True), distinct=True
            ),
            _fotos_count=Count('fotos', distinct=True),
        )
    )


class NoticiasBaseMixin:
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        portal = getattr(self.request, 'portal', None)
        categorias = _cache_do_portal(portal, 'categorias_sidebar', _lista_categorias)
        populares = _cache_do_portal(portal, 'noticias_populares', _lista_populares)
        destaques = _cache_do_portal(portal, 'noticias_destaques_v2', _lista_destaques)
        context['categorias'] = categorias
        context['noticias_populares'] = populares
        context['noticias_destaques'] = destaques
        context['manchete_urgente'] = destaques[0] if destaques else None
        context['ordenacao_atual'] = self.request.GET.get('ordenacao', '-data_publicacao')
        context['busca'] = self.request.GET.get('q', '').strip()
        context['total_noticias'] = _publicas().count()
        return context

    def _usuario_ve_exclusivo(self):
        user = self.request.user
        if not user.is_authenticated:
            return False
        if user.is_staff:
            return True
        perfil = getattr(user, 'perfil', None)
        return bool(perfil and perfil.is_assinante)


class NoticiaListView(NoticiasBaseMixin, ListView):
    model = Noticia
    template_name = 'noticias/index.html'
    context_object_name = 'noticias'
    paginate_by = 8

    def get_queryset(self):
        ordenacao = self.request.GET.get('ordenacao', '-data_publicacao')
        ordenacoes_validas = {
            '-data_publicacao': '-data_publicacao',
            'data_publicacao': 'data_publicacao',
            '-visualizacoes': '-visualizacoes',
        }
        ordenacao = ordenacoes_validas.get(ordenacao, '-data_publicacao')
        queryset = _qs_noticias().order_by(ordenacao)

        categoria_id = self.request.GET.get('categoria')
        if categoria_id and categoria_id != '0':
            queryset = queryset.filter(categoria_id=categoria_id)

        busca = self.request.GET.get('q', '').strip()
        if busca:
            queryset = queryset.filter(
                Q(titulo__icontains=busca) | Q(conteudo__icontains=busca)
            )
        if not self._usuario_ve_exclusivo():
            queryset = queryset.filter(exclusivo_assinantes=False)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        categoria_id = self.request.GET.get('categoria')
        try:
            context['categoria_selecionada'] = int(categoria_id) if categoria_id else 0
        except (TypeError, ValueError):
            context['categoria_selecionada'] = 0
        if (
            not context.get('categoria')
            and not context.get('busca')
            and context.get('page_obj')
            and context['page_obj'].number == 1
        ):
            base = _qs_noticias()
            if not self._usuario_ve_exclusivo():
                base = base.filter(exclusivo_assinantes=False)
            context['noticias_com_video'] = list(
                base.exclude(video='')
                .exclude(video__isnull=True)
                .order_by('-data_publicacao')[:6]
            )
            blocos = []
            for cat in context.get('categorias', [])[:6]:
                itens = list(
                    base.filter(categoria=cat).order_by('-data_publicacao')[:4]
                )
                if itens:
                    blocos.append({'categoria': cat, 'noticias': itens})
            context['blocos_categoria'] = blocos
        return context

    def render_to_response(self, context, **response_kwargs):
        response = super().render_to_response(context, **response_kwargs)
        from plataforma.services.leitura import registrar_leitura
        registrar_leitura(self.request, tipo='home', referencia='home')
        return response


class NoticiaDetailView(NoticiasBaseMixin, DetailView):
    model = Noticia
    template_name = 'noticias/detalhe.html'
    context_object_name = 'noticia'
    pk_url_kwarg = 'id'

    def get_queryset(self):
        return _qs_noticias()

    def get(self, request, *args, **kwargs):
        self.object = self.get_object()
        from plataforma.seo.meta import slug_noticia
        if kwargs.get('slug') != slug_noticia(self.object):
            # Endereço antigo (/noticia/<id>/) ou slug desatualizado: 301 para a URL amigável.
            return redirect(self.object.get_absolute_url(), permanent=True)
        from plataforma.services.leitura import registrar_leitura
        # O contador da notícia só sobe para leitor real e não repetido (sem robôs nem equipe).
        contada = registrar_leitura(
            request, tipo='noticia', noticia=self.object, referencia=str(self.object.pk),
        )
        if contada:
            Noticia.objects.filter(pk=self.object.pk).update(visualizacoes=F('visualizacoes') + 1)
            self.object.refresh_from_db(fields=['visualizacoes'])
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        noticia = self.object
        perfil = getattr(self.request.user, 'perfil', None) if self.request.user.is_authenticated else None
        context['pode_ver_exclusivo'] = (
            not noticia.exclusivo_assinantes
            or is_platform_master(self.request.user)
            or bool(getattr(self.request, 'membership', None))
            or (perfil and perfil.is_assinante)
        )
        relacionadas = list(
            _qs_noticias()
            .filter(categoria=noticia.categoria, exclusivo_assinantes=False)
            .exclude(id=noticia.id)
            .order_by('-data_publicacao')[:6]
        ) if noticia.categoria_id else []
        if len(relacionadas) < 3:
            # Completa com as mais recentes do portal: toda notícia ganha links internos.
            ja = {n.pk for n in relacionadas} | {noticia.pk}
            relacionadas += list(
                _qs_noticias().filter(exclusivo_assinantes=False).exclude(id__in=ja)
                .order_by('-data_publicacao')[:6 - len(relacionadas)]
            )
        context['noticias_relacionadas'] = relacionadas[:6]
        from plataforma.seo.meta import contexto_seo_noticia
        context.update(contexto_seo_noticia(noticia, self.request))
        context['comentarios'] = (
            Comentario.objects.filter(noticia=noticia, ativo=True)
            .select_related('usuario', 'usuario__perfil')[:50]
        )
        context['comentario_form'] = ComentarioForm(autenticado=self.request.user.is_authenticated)
        context['total_curtidas'] = noticia.curtidas.count()
        if self.request.user.is_authenticated:
            context['usuario_curtiu'] = Curtida.objects.filter(
                noticia=noticia, usuario=self.request.user,
            ).exists()
        else:
            from .services.engajamento import id_visitante
            vid = id_visitante(self.request)
            context['usuario_curtiu'] = bool(vid) and Curtida.objects.filter(
                noticia=noticia, visitante=vid, usuario__isnull=True,
            ).exists()
        context['share_url'] = context['seo_url_propria']
        context['share_text'] = noticia.titulo
        return context


class NoticiaPorCategoriaListView(NoticiasBaseMixin, ListView):
    model = Noticia
    template_name = 'noticias/index.html'
    context_object_name = 'noticias'
    paginate_by = 8

    def get_queryset(self):
        self.categoria = get_object_or_404(Categoria, slug=self.kwargs['slug'])
        qs = _qs_noticias().filter(categoria=self.categoria).order_by('-data_publicacao')
        if not self._usuario_ve_exclusivo():
            qs = qs.filter(exclusivo_assinantes=False)
        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['categoria'] = self.categoria
        context['categoria_selecionada'] = self.categoria.id
        return context

    def render_to_response(self, context, **response_kwargs):
        response = super().render_to_response(context, **response_kwargs)
        from plataforma.services.leitura import registrar_leitura
        registrar_leitura(
            self.request,
            tipo='categoria',
            referencia=(getattr(self, 'categoria', None) and self.categoria.slug) or 'categoria',
        )
        return response


class NoticiaVideoListView(NoticiasBaseMixin, ListView):
    model = Noticia
    template_name = 'noticias/index.html'
    context_object_name = 'noticias'
    paginate_by = 8

    def get_queryset(self):
        qs = (
            _qs_noticias()
            .exclude(video='')
            .exclude(video__isnull=True)
            .order_by('-data_publicacao')
        )
        if not self._usuario_ve_exclusivo():
            qs = qs.filter(exclusivo_assinantes=False)
        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['pagina_videos'] = True
        return context


class ContribuicaoCreateView(CreateView):
    model = Contribuicao
    form_class = ContribuicaoForm
    template_name = 'noticias/contribuir.html'
    success_url = reverse_lazy('contribuir')

    def dispatch(self, request, *args, **kwargs):
        from django.conf import settings
        from plataforma.security import throttle_blocked, throttle_response
        from .mixins import exigir_recurso_publico
        exigir_recurso_publico(request, 'envios_leitores')
        if request.method == 'POST' and throttle_blocked(
            request,
            'contribuir',
            settings.SENSITIVE_THROTTLE_LIMIT,
            settings.SENSITIVE_THROTTLE_WINDOW,
        ):
            return throttle_response()
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['extra_files'] = self.request.FILES.getlist('fotos')
        portal = getattr(self.request, 'portal', None)
        kwargs['cidade'] = portal.cidade if portal else ''
        kwargs['portal'] = portal
        return kwargs

    def form_valid(self, form):
        extras = list(self.request.FILES.getlist('fotos'))
        if not form.instance.imagem and extras:
            form.instance.imagem = extras.pop(0)
        form.instance.status = 'pendente'
        form.instance.portal = self.request.portal
        portal = self.request.portal
        nome = portal.nome if portal else 'portal'
        cidade = portal.cidade if portal else 'sua cidade'
        messages.success(
            self.request,
            f'Envio recebido! Sua publicação está na fila de análise do {nome}. '
            f'A equipe de {cidade} revisa em breve — obrigado por participar.',
        )
        limpar_cache_portal(self.request.portal)
        response = super().form_valid(form)
        anexar_fotos_envio(self.object, extras)
        return response

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['categorias'] = Categoria.objects.order_by('nome')
        return context


class PainelModeracaoView(PortalRoleRequiredMixin, ListView):
    """Painel de envios do portal atual (admin/moderador ou master)."""
    model = Contribuicao
    template_name = 'noticias/painel.html'
    context_object_name = 'envios'
    paginate_by = 15
    login_url = reverse_lazy('entrar')
    papeis_permitidos = tuple(PAPEIS_MODERACAO)

    def get_queryset(self):
        status = self.request.GET.get('status', 'pendente')
        return Contribuicao.objects.filter(status=status).select_related(
            'categoria'
        ).prefetch_related('fotos')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['filtro_status'] = self.request.GET.get('status', 'pendente')
        context['contagem_pendente'] = Contribuicao.objects.filter(status='pendente').count()
        context['contagem_aprovado'] = Contribuicao.objects.filter(status='aprovado').count()
        context['contagem_rejeitado'] = Contribuicao.objects.filter(status='rejeitado').count()
        return context


class AprovarEnvioView(PortalRoleRequiredMixin, View):
    login_url = reverse_lazy('entrar')
    papeis_permitidos = tuple(PAPEIS_MODERACAO)

    def post(self, request, pk):
        contrib = get_object_or_404(Contribuicao, pk=pk, status='pendente')
        criar_noticia_de_contribuicao(contrib)
        contrib.status = 'aprovado'
        contrib.save(update_fields=['status'])
        limpar_cache_portal(request.portal)
        messages.success(request, f'"{contrib.titulo}" publicado no portal!')
        return redirect('painel')


class RejeitarEnvioView(PortalRoleRequiredMixin, View):
    login_url = reverse_lazy('entrar')
    papeis_permitidos = tuple(PAPEIS_MODERACAO)

    def post(self, request, pk):
        contrib = get_object_or_404(Contribuicao, pk=pk, status='pendente')
        contrib.status = 'rejeitado'
        contrib.save(update_fields=['status'])
        messages.warning(request, f'Envio "{contrib.titulo}" marcado como não publicado.')
        return redirect('painel')
