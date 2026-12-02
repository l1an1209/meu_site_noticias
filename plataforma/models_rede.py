"""Notícia central da rede e o registro de cada destino.

A matéria central não aparece sozinha nos portais. Cada destino recebe
uma cópia em `noticias.Noticia`, ligada a este registro.
"""
from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.db import models


def upload_capa_rede(instance, filename):
    ext = Path(filename or '').suffix.lower() or '.jpg'
    if ext not in {'.png', '.jpg', '.jpeg', '.webp', '.gif'}:
        ext = '.jpg'
    return f'rede/capas/{uuid4().hex}{ext}'


def upload_video_rede(instance, filename):
    ext = Path(filename or '').suffix.lower() or '.mp4'
    if ext not in {'.mp4', '.webm'}:
        ext = '.mp4'
    return f'rede/videos/{uuid4().hex}{ext}'


UFS_REDE = (
    'AC', 'AL', 'AP', 'AM', 'BA', 'CE', 'DF', 'ES', 'GO', 'MA', 'MT', 'MS',
    'MG', 'PA', 'PB', 'PR', 'PE', 'PI', 'RJ', 'RN', 'RS', 'RO', 'RR', 'SC',
    'SP', 'SE', 'TO',
)


class NoticiaCentral(models.Model):
    """Conteúdo escrito uma vez no Master, antes de ir aos portais."""

    ALCANCE_NACIONAL = 'nacional'
    ALCANCE_ESTADUAL = 'estadual'
    ALCANCE_MUNICIPAL = 'municipal'
    ALCANCE_CHOICES = (
        (ALCANCE_NACIONAL, 'Nacional'),
        (ALCANCE_ESTADUAL, 'Estadual'),
        (ALCANCE_MUNICIPAL, 'Municipal'),
    )

    STATUS_RASCUNHO = 'rascunho'
    STATUS_REVISAO = 'em_revisao'
    STATUS_AGENDADA = 'agendada'
    STATUS_PUBLICADA = 'publicada'
    STATUS_ARQUIVADA = 'arquivada'
    STATUS_CHOICES = (
        (STATUS_RASCUNHO, 'Rascunho'),
        (STATUS_REVISAO, 'Em revisão'),
        (STATUS_AGENDADA, 'Agendada'),
        (STATUS_PUBLICADA, 'Publicada'),
        (STATUS_ARQUIVADA, 'Arquivada'),
    )

    MODO_SELECIONADOS = 'selecionados'
    MODO_CIDADE = 'cidade'
    MODO_ESTADO = 'estado'
    MODO_REGIAO = 'regiao'
    MODO_TODOS = 'todos'
    MODO_AUTOMATICO = 'automatico'
    MODO_CHOICES = (
        (MODO_AUTOMATICO, 'Automático pela geografia da notícia (Rede Estadual)'),
        (MODO_SELECIONADOS, 'Portais selecionados'),
        (MODO_CIDADE, 'Portais de uma cidade'),
        (MODO_ESTADO, 'Portais de um estado'),
        (MODO_REGIAO, 'Portais de uma região'),
        (MODO_TODOS, 'Todos os portais ativos elegíveis'),
    )

    titulo = models.CharField(max_length=200)
    resumo = models.CharField(max_length=300, blank=True)
    conteudo = models.TextField()
    imagem = models.ImageField(upload_to=upload_capa_rede, blank=True, null=True)
    imagem_alt = models.CharField('texto alternativo da imagem', max_length=180, blank=True)
    video = models.FileField(
        'vídeo',
        upload_to=upload_video_rede,
        blank=True,
        null=True,
        help_text='MP4 ou WebM, até 50 MB. Vai junto com a notícia para cada portal.',
    )
    video_url = models.URLField(
        'link do vídeo',
        max_length=300,
        blank=True,
        default='',
        help_text='Link do YouTube ou Vimeo. Alternativa ao arquivo de vídeo.',
    )
    categoria_nome = models.CharField(max_length=100)
    cidade = models.CharField(max_length=80, blank=True)
    estado = models.CharField(max_length=2, blank=True, choices=[(uf, uf) for uf in UFS_REDE])
    tags = models.CharField(max_length=200, blank=True, help_text='Separadas por vírgula.')
    fonte = models.CharField(max_length=160, blank=True)
    autoria = models.CharField(max_length=100, blank=True)
    credito_imagem = models.CharField(max_length=160, blank=True)
    alcance = models.CharField(max_length=16, choices=ALCANCE_CHOICES, default=ALCANCE_NACIONAL)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_RASCUNHO, db_index=True)
    agendado_para = models.DateTimeField(null=True, blank=True)
    modo_destino = models.CharField(max_length=16, choices=MODO_CHOICES, default=MODO_SELECIONADOS)
    filtro_cidade = models.CharField(max_length=80, blank=True)
    filtro_estado = models.CharField(max_length=2, blank=True)
    filtro_regiao = models.CharField(max_length=120, blank=True)
    confirmar_fora = models.BooleanField(
        default=False,
        help_text='Permite destinos fora da cidade ou do estado desta notícia.',
    )
    portais_destino = models.ManyToManyField(
        'plataforma.Portal',
        blank=True,
        related_name='noticias_rede_selecionadas',
    )
    criado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='noticias_rede_criadas',
    )
    revisado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='noticias_rede_revisadas',
    )
    ultimo_erro = models.TextField(blank=True)
    geo_classificacao = models.JSONField(
        default=dict,
        blank=True,
        help_text='Última classificação geográfica automática (estado, cidade, abrangência, evidências).',
    )
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)
    publicado_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        app_label = 'plataforma'
        ordering = ['-criado_em']
        verbose_name = 'Notícia da rede'
        verbose_name_plural = 'Notícias da rede'

    def __str__(self):
        return self.titulo


class DistribuicaoNoticia(models.Model):
    """Uma tentativa de entrega da notícia central a um portal."""

    STATUS_PENDENTE = 'pendente'
    STATUS_PROCESSANDO = 'processando'
    STATUS_PUBLICADO = 'publicado'
    STATUS_FALHOU = 'falhou'
    STATUS_RETIRADA = 'retirada'
    STATUS_EXCLUIDA = 'excluida'
    STATUS_CHOICES = (
        (STATUS_PENDENTE, 'Pendente'),
        (STATUS_PROCESSANDO, 'Processando'),
        (STATUS_PUBLICADO, 'Publicado'),
        (STATUS_FALHOU, 'Falhou'),
        (STATUS_RETIRADA, 'Retirada'),
        (STATUS_EXCLUIDA, 'Excluída pelo portal'),
    )

    noticia_central = models.ForeignKey(
        NoticiaCentral,
        on_delete=models.CASCADE,
        related_name='distribuicoes',
    )
    portal = models.ForeignKey(
        'plataforma.Portal',
        on_delete=models.CASCADE,
        related_name='distribuicoes_rede',
    )
    noticia = models.ForeignKey(
        'noticias.Noticia',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='distribuicao_rede',
    )
    status = models.CharField(
        max_length=16,
        choices=STATUS_CHOICES,
        default=STATUS_PENDENTE,
        db_index=True,
    )
    erro = models.TextField(blank=True)
    tentativas = models.PositiveIntegerField(default=0)
    capa_nome = models.CharField(max_length=255, blank=True)
    video_nome = models.CharField(max_length=255, blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)
    publicado_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        app_label = 'plataforma'
        ordering = ['portal__nome']
        verbose_name = 'Distribuição de notícia'
        verbose_name_plural = 'Distribuições de notícias'
        constraints = [
            models.UniqueConstraint(
                fields=['noticia_central', 'portal'],
                name='uniq_distribuicao_central_portal',
            ),
        ]

    def __str__(self):
        return f'{self.noticia_central_id} → {self.portal_id} ({self.status})'
