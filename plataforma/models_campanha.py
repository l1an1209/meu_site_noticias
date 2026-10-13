"""Campanha local aprovada no Master. Não cobra e não guarda receita."""
from django.conf import settings
from django.db import models

from noticias.image_utils import upload_path_anuncio


class PreferenciaAnuncio(models.Model):
    """Quais posições deste portal podem aparecer. Sem linha, as posições atuais seguem ligadas."""

    portal = models.OneToOneField(
        'plataforma.Portal',
        on_delete=models.CASCADE,
        related_name='preferencia_anuncio',
    )
    top = models.BooleanField(default=True)
    sidebar = models.BooleanField(default=True)
    article = models.BooleanField(default=True)
    feed = models.BooleanField(default=True)
    mobile = models.BooleanField(default=True)
    rodape = models.BooleanField(default=False)

    class Meta:
        app_label = 'plataforma'
        verbose_name = 'Posições de anúncio'
        verbose_name_plural = 'Posições de anúncio'

    SLOTS = ('top', 'sidebar', 'article', 'feed', 'mobile', 'rodape')

    def slot_ativo(self, slot):
        if slot not in self.SLOTS:
            return False
        return bool(getattr(self, slot))


class CampanhaLocal(models.Model):
    STATUS_RASCUNHO = 'rascunho'
    STATUS_ANALISE = 'em_analise'
    STATUS_APROVADA = 'aprovada'
    STATUS_RECUSADA = 'recusada'
    STATUS_ENCERRADA = 'encerrada'
    STATUS_CHOICES = (
        (STATUS_RASCUNHO, 'Rascunho'),
        (STATUS_ANALISE, 'Em análise'),
        (STATUS_APROVADA, 'Aprovada'),
        (STATUS_RECUSADA, 'Recusada'),
        (STATUS_ENCERRADA, 'Encerrada'),
    )
    POSICOES = (
        ('top', 'Topo'),
        ('sidebar', 'Lateral'),
        ('article', 'Dentro da notícia'),
        ('feed', 'Entre notícias'),
        ('rodape', 'Rodapé'),
    )

    portal = models.ForeignKey(
        'plataforma.Portal',
        on_delete=models.CASCADE,
        related_name='campanhas_locais',
    )
    anunciante = models.CharField(max_length=120)
    titulo = models.CharField(max_length=140)
    posicao = models.CharField(max_length=16, choices=POSICOES)
    inicio = models.DateField()
    fim = models.DateField()
    url_destino = models.URLField()
    imagem = models.ImageField(upload_to=upload_path_anuncio, blank=True, null=True)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_ANALISE, db_index=True)
    impressoes = models.PositiveIntegerField(default=0)
    cliques = models.PositiveIntegerField(default=0)
    motivo = models.CharField(max_length=200, blank=True)
    criado_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='campanhas_criadas',
    )
    decidido_por = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='campanhas_decididas',
    )
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = 'plataforma'
        ordering = ['-criado_em']
        verbose_name = 'Campanha local'
        verbose_name_plural = 'Campanhas locais'

    def __str__(self):
        return self.titulo
