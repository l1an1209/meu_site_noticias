from django.conf import settings
from django.db import models
from django.utils.text import slugify

from plataforma.defaults import assign_default_portal
from plataforma.managers import TenantManager

from .image_utils import (
    is_new_upload,
    optimize_image_field,
    upload_path_anuncio,
    upload_path_contrib,
    upload_path_contrib_galeria,
    upload_path_galeria,
    upload_path_noticia,
    upload_path_video_contrib,
    upload_path_video_noticia,
)

class Categoria(models.Model):
    portal = models.ForeignKey(
        'plataforma.Portal',
        on_delete=models.CASCADE,
        related_name='categorias',
        db_index=True,
    )
    nome = models.CharField(max_length=100)
    slug = models.SlugField(blank=True)

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ['nome']
        verbose_name = 'Categoria'
        verbose_name_plural = 'Categorias'
        constraints = [
            models.UniqueConstraint(
                fields=['portal', 'slug'],
                name='uniq_categoria_portal_slug',
            ),
        ]

    def save(self, *args, **kwargs):
        assign_default_portal(self)
        if not self.slug:
            self.slug = slugify(self.nome)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.nome

class Noticia(models.Model):
    portal = models.ForeignKey(
        'plataforma.Portal',
        on_delete=models.CASCADE,
        related_name='noticias',
        db_index=True,
    )
    titulo = models.CharField(max_length=200)
    conteudo = models.TextField()
    resumo = models.CharField(max_length=300, blank=True)
    autor = models.CharField(max_length=100, blank=True, default='Redação')
    data_publicacao = models.DateTimeField(auto_now_add=True)
    imagem = models.ImageField(
        upload_to=upload_path_noticia,
        blank=True,
        null=True,
        help_text='Foto principal (capa) da notícia.',
    )
    video = models.FileField(
        upload_to=upload_path_video_noticia,
        blank=True,
        null=True,
        help_text='Vídeo da notícia (MP4, WebM).',
    )
    video_url = models.URLField(
        'link do vídeo',
        max_length=300,
        blank=True,
        default='',
        help_text='Link do YouTube ou Vimeo. Usado quando não há arquivo de vídeo.',
    )
    exclusivo_assinantes = models.BooleanField(
        default=False,
        help_text='Somente usuários assinantes / parceiros podem ver o conteúdo completo.',
    )
    categoria = models.ForeignKey(
        Categoria,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='noticias',
    )
    visualizacoes = models.PositiveIntegerField(default=0)
    publicada = models.BooleanField(
        default=True,
        db_index=True,
        verbose_name='Publicada no site',
        help_text='Desmarcada, a notícia sai do site (capa, busca, categorias, faixa e sitemap) e fica só no painel.',
    )
    fonte_nome = models.CharField(
        max_length=160, blank=True, verbose_name='Fonte original',
        help_text='Veículo ou órgão de onde a informação foi apurada (opcional).',
    )
    fonte_url = models.URLField(
        max_length=500, blank=True, verbose_name='Link da fonte',
        help_text='Endereço da reportagem ou nota original (opcional).',
    )
    destaque = models.BooleanField(default=False)
    urgente = models.BooleanField(
        default=False,
        verbose_name='Urgente',
        help_text='Abre a faixa de manchetes com o selo "Urgente" nas 12 horas seguintes à publicação.',
    )
    criado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='noticias_criadas',
    )
    origem_central = models.ForeignKey(
        'plataforma.NoticiaCentral',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='copias',
    )
    editada_localmente = models.BooleanField(
        default=False,
        help_text='Se o portal alterou o texto, a rede não substitui esta cópia.',
    )
    atualizado_em = models.DateTimeField(null=True, blank=True)

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ['-data_publicacao']
        indexes = [
            models.Index(fields=['portal', '-data_publicacao']),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['portal', 'origem_central'],
                condition=models.Q(origem_central__isnull=False),
                name='uniq_noticia_portal_origem_central',
            ),
        ]

    def __str__(self):
        return self.titulo

    def get_absolute_url(self):
        """URL amigável (/noticia/<id>/<slug>/). /noticia/<id>/ continua valendo e redireciona."""
        from plataforma.seo.meta import caminho_noticia
        return caminho_noticia(self)

    @property
    def resumo_curto(self):
        if self.resumo:
            return self.resumo
        words = self.conteudo.split()
        return ' '.join(words[:25]) + ('...' if len(words) > 25 else '')

    @property
    def total_curtidas(self):
        cached = getattr(self, '_curtidas_count', None)
        if cached is not None:
            return cached
        return self.curtidas.count()

    @property
    def total_comentarios(self):
        cached = getattr(self, '_comentarios_count', None)
        if cached is not None:
            return cached
        return self.comentarios.filter(ativo=True).count()

    @property
    def tem_video(self):
        return bool(self.video)

    @property
    def video_embed_url(self):
        """Player do YouTube/Vimeo quando a notícia usa link em vez de arquivo."""
        if self.video or not self.video_url:
            return ''
        from noticias.video_links import url_incorporada
        return url_incorporada(self.video_url)

    @property
    def imagens_galeria(self):
        """Capa + fotos extras, na ordem da galeria."""
        fotos = []
        if self.imagem:
            fotos.append({'url': self.imagem.url, 'legenda': '', 'principal': True})
        for item in self.fotos.all():
            if item.imagem:
                fotos.append({
                    'url': item.imagem.url,
                    'legenda': item.legenda or '',
                    'principal': False,
                })
        return fotos

    @property
    def total_fotos(self):
        extra = getattr(self, '_fotos_count', None)
        if extra is None:
            extra = self.fotos.count()
        return extra + (1 if self.imagem else 0)

    def save(self, *args, **kwargs):
        if not getattr(self, '_optimizing', False):
            assign_default_portal(self)
        if self.pk and not getattr(self, '_optimizing', False):
            antigo = type(self).all_objects.filter(pk=self.pk).values(
                'titulo', 'resumo', 'conteudo', 'autor', 'categoria_id',
            ).first()
            if antigo and (
                antigo['titulo'] != self.titulo
                or antigo['resumo'] != self.resumo
                or antigo['conteudo'] != self.conteudo
                or antigo['autor'] != self.autor
                or antigo['categoria_id'] != self.categoria_id
            ):
                from django.utils import timezone
                self.atualizado_em = timezone.now()
        if getattr(self, '_optimizing', False):
            super().save(*args, **kwargs)
            return
        novo = is_new_upload(self.imagem)
        super().save(*args, **kwargs)
        if novo and optimize_image_field(self.imagem):
            self._optimizing = True
            super().save(update_fields=['imagem'])


class Contribuicao(models.Model):
    TIPO_CHOICES = [
        ('cliente', 'Morador / Cliente'),
        ('loja', 'Loja / Comércio'),
        ('empresa', 'Empresa parceira'),
    ]
    STATUS_CHOICES = [
        ('pendente', 'Aguardando sua análise'),
        ('aprovado', 'Publicado no site'),
        ('rejeitado', 'Não publicado'),
    ]

    portal = models.ForeignKey(
        'plataforma.Portal',
        on_delete=models.CASCADE,
        related_name='contribuicoes',
        db_index=True,
    )
    titulo = models.CharField(max_length=200, verbose_name='Título')
    conteudo = models.TextField(verbose_name='Texto completo')
    nome = models.CharField(max_length=100, verbose_name='Nome ou loja')
    email = models.EmailField(verbose_name='E-mail')
    telefone = models.CharField(max_length=20, blank=True, verbose_name='WhatsApp / telefone')
    tipo = models.CharField(max_length=20, choices=TIPO_CHOICES, default='cliente', verbose_name='Quem enviou')
    categoria = models.ForeignKey(
        Categoria,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name='Categoria sugerida',
    )
    imagem = models.ImageField(upload_to=upload_path_contrib, blank=True, null=True)
    video = models.FileField(
        upload_to=upload_path_video_contrib,
        blank=True,
        null=True,
        verbose_name='Vídeo (opcional)',
        help_text='MP4 ou WebM, até 50 MB.',
    )
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default='pendente',
        db_index=True,
    )
    data_envio = models.DateTimeField(auto_now_add=True, verbose_name='Data do envio')
    observacao_admin = models.TextField(blank=True, verbose_name='Sua observação (interna)')

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        ordering = ['-data_envio']
        verbose_name = 'Envio aguardando análise'
        verbose_name_plural = 'Envios da comunidade (analisar aqui)'
        indexes = [
            models.Index(fields=['portal', 'status', '-data_envio']),
        ]

    def __str__(self):
        return f'{self.titulo} — {self.nome}'

    @property
    def imagens_galeria(self):
        fotos = []
        if self.imagem:
            fotos.append(self.imagem)
        for item in self.fotos.all():
            if item.imagem:
                fotos.append(item.imagem)
        return fotos

    def save(self, *args, **kwargs):
        if not getattr(self, '_optimizing', False):
            assign_default_portal(self)
        if getattr(self, '_optimizing', False):
            super().save(*args, **kwargs)
            return
        novo = is_new_upload(self.imagem)
        super().save(*args, **kwargs)
        if novo and optimize_image_field(self.imagem):
            self._optimizing = True
            super().save(update_fields=['imagem'])


class Anuncio(models.Model):
    """Anúncio exibido somente nos espaços reservados do layout."""
    SLOT_CHOICES = [
        ('top', 'Banner topo (abaixo do menu)'),
        ('sidebar', 'Barra lateral (desktop)'),
        ('article', 'Dentro da notícia'),
        ('feed', 'Entre notícias (lista)'),
        ('mobile', 'Entre conteúdos no celular'),
    ]

    portal = models.ForeignKey(
        'plataforma.Portal',
        on_delete=models.CASCADE,
        related_name='anuncios',
        db_index=True,
    )
    slot = models.CharField(max_length=20, choices=SLOT_CHOICES, verbose_name='Posição')
    titulo_interno = models.CharField(max_length=100, verbose_name='Nome do anunciante')
    ativo = models.BooleanField(default=False, verbose_name='Exibir no site')
    codigo_html = models.TextField(
        blank=True,
        help_text='Cole aqui o código do Google AdSense ou HTML do parceiro.',
        verbose_name='Código HTML (AdSense)',
    )
    imagem = models.ImageField(upload_to=upload_path_anuncio, blank=True, null=True)
    link = models.URLField(blank=True, verbose_name='Link ao clicar na imagem')

    objects = TenantManager()
    all_objects = models.Manager()

    class Meta:
        verbose_name = 'Anúncio'
        verbose_name_plural = 'Anúncios (espaços reservados)'
        constraints = [
            models.UniqueConstraint(
                fields=['portal', 'slot'],
                name='uniq_anuncio_portal_slot',
            ),
        ]

    def __str__(self):
        return f'{self.get_slot_display()} — {self.titulo_interno}'

    def save(self, *args, **kwargs):
        assign_default_portal(self)
        super().save(*args, **kwargs)

    @property
    def tem_conteudo(self):
        return self.ativo and (bool(self.codigo_html.strip()) or self.imagem)


class Perfil(models.Model):
    TIPO_CHOICES = [
        ('morador', 'Morador'),
        ('loja', 'Loja / Comércio'),
        ('assinante', 'Assinante / Parceiro'),
    ]

    usuario = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='perfil',
    )
    tipo_conta = models.CharField(max_length=20, choices=TIPO_CHOICES, default='morador')
    telefone = models.CharField(max_length=20, blank=True)
    is_assinante = models.BooleanField(
        default=False,
        help_text='Acesso a conteúdos exclusivos e parcerias fechadas.',
    )
    bio = models.CharField(max_length=200, blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Perfil de usuário'
        verbose_name_plural = 'Perfis de usuários'

    def __str__(self):
        return self.usuario.get_username()

    @property
    def badge_label(self):
        if self.is_assinante:
            return 'Assinante'
        if self.tipo_conta == 'loja':
            return 'Loja parceira'
        return 'Morador'


class Comentario(models.Model):
    noticia = models.ForeignKey(Noticia, on_delete=models.CASCADE, related_name='comentarios')
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='comentarios',
        null=True,
        blank=True,
        help_text='Vazio quando o comentário foi feito por visitante sem conta.',
    )
    nome_visitante = models.CharField('Nome do visitante', max_length=60, blank=True)
    visitante = models.CharField(max_length=40, blank=True, db_index=True, editable=False)
    texto = models.TextField(max_length=1000)
    ativo = models.BooleanField(default=True, help_text='Desmarque para ocultar no site')
    denuncias = models.PositiveSmallIntegerField('Denúncias', default=0)
    data_criacao = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-data_criacao']
        verbose_name = 'Comentário'
        verbose_name_plural = 'Comentários'

    @property
    def autor_nome(self):
        if self.usuario_id:
            return self.usuario.get_username()
        return self.nome_visitante or 'Visitante'

    def __str__(self):
        return f'{self.autor_nome} em {self.noticia.titulo[:30]}'


class Curtida(models.Model):
    noticia = models.ForeignKey(Noticia, on_delete=models.CASCADE, related_name='curtidas')
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='curtidas',
        null=True,
        blank=True,
    )
    # Identificador anônimo (hash do cookie funcional do navegador); vazio quando há conta.
    visitante = models.CharField(max_length=40, blank=True, db_index=True, editable=False)
    data_criacao = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('noticia', 'usuario')
        constraints = [
            models.UniqueConstraint(
                fields=['noticia', 'visitante'],
                condition=~models.Q(visitante=''),
                name='curtida_unica_por_visitante',
            ),
        ]
        verbose_name = 'Curtida'
        verbose_name_plural = 'Curtidas'

    def __str__(self):
        quem = self.usuario or 'visitante'
        return f'{quem} curtiu {self.noticia_id}'


class NoticiaImagem(models.Model):
    noticia = models.ForeignKey(Noticia, on_delete=models.CASCADE, related_name='fotos')
    imagem = models.ImageField(upload_to=upload_path_galeria)
    legenda = models.CharField(max_length=200, blank=True)
    ordem = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['ordem', 'id']
        verbose_name = 'Foto da notícia'
        verbose_name_plural = 'Fotos da notícia (galeria)'

    def __str__(self):
        return f'Foto {self.ordem} — {self.noticia_id}'

    def save(self, *args, **kwargs):
        if getattr(self, '_optimizing', False):
            super().save(*args, **kwargs)
            return
        novo = is_new_upload(self.imagem)
        super().save(*args, **kwargs)
        if novo and optimize_image_field(self.imagem):
            self._optimizing = True
            super().save(update_fields=['imagem'])


class ContribuicaoImagem(models.Model):
    contribuicao = models.ForeignKey(
        Contribuicao, on_delete=models.CASCADE, related_name='fotos'
    )
    imagem = models.ImageField(upload_to=upload_path_contrib_galeria)
    ordem = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['ordem', 'id']
        verbose_name = 'Foto do envio'
        verbose_name_plural = 'Fotos dos envios'

    def __str__(self):
        return f'Foto {self.pk} — envio {self.contribuicao_id}'

    def save(self, *args, **kwargs):
        if getattr(self, '_optimizing', False):
            super().save(*args, **kwargs)
            return
        novo = is_new_upload(self.imagem)
        super().save(*args, **kwargs)
        if novo and optimize_image_field(self.imagem):
            self._optimizing = True
            super().save(update_fields=['imagem'])