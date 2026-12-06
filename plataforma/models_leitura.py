"""Leituras agregadas dos portais. Não guarda IP, cookie nem URL de origem."""
from django.db import models


class LeituraDiaria(models.Model):
    TIPO_HOME = 'home'
    TIPO_NOTICIA = 'noticia'
    TIPO_CATEGORIA = 'categoria'
    TIPO_PAGINA = 'pagina'
    ORIGEM_DIRETO = 'direto'
    ORIGEM_BUSCA = 'busca'
    ORIGEM_SOCIAL = 'social'
    ORIGEM_INTERNO = 'interno'
    ORIGEM_OUTRO = 'outro'
    DISP_DESKTOP = 'desktop'
    DISP_MOBILE = 'mobile'
    DISP_TABLET = 'tablet'
    DISP_DESCONHECIDO = 'desconhecido'

    portal = models.ForeignKey(
        'plataforma.Portal',
        on_delete=models.CASCADE,
        related_name='leituras_diarias',
    )
    noticia = models.ForeignKey(
        'noticias.Noticia',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='leituras_diarias',
    )
    dia = models.DateField(db_index=True)
    tipo = models.CharField(max_length=16)
    origem = models.CharField(max_length=16)
    dispositivo = models.CharField(max_length=16)
    referencia = models.CharField(max_length=80, blank=True)
    visualizacoes = models.PositiveIntegerField(default=0)
    visitas = models.PositiveIntegerField(default=0)

    class Meta:
        app_label = 'plataforma'
        verbose_name = 'Leitura diária'
        verbose_name_plural = 'Leituras diárias'
        constraints = [
            models.UniqueConstraint(
                fields=['portal', 'dia', 'tipo', 'origem', 'dispositivo', 'referencia'],
                name='uniq_leitura_diaria_recorte',
            ),
        ]

    def __str__(self):
        return f'{self.portal_id} {self.dia} {self.tipo}'


class LeituraHoraria(models.Model):
    """Visualizações por portal, dia e hora local. Só totais: sem leitor, IP ou cookie."""

    portal = models.ForeignKey('plataforma.Portal', on_delete=models.CASCADE, related_name='leituras_horarias')
    dia = models.DateField(db_index=True)
    hora = models.PositiveSmallIntegerField()
    visualizacoes = models.PositiveIntegerField(default=0)

    class Meta:
        app_label = 'plataforma'
        verbose_name = 'Leitura por hora'
        verbose_name_plural = 'Leituras por hora'
        constraints = [
            models.UniqueConstraint(fields=['portal', 'dia', 'hora'], name='uniq_leitura_horaria'),
        ]

    def __str__(self):
        return f'{self.portal_id} {self.dia} {self.hora}h'


class ComportamentoLeitura(models.Model):
    """Como as notícias são lidas: soma de tempo ativo e de quem chegou ao fim do texto.

    Agregado por portal, notícia e dia. Cada leitor contribui no máximo uma vez por
    notícia; nada que identifique o leitor é guardado.
    """

    portal = models.ForeignKey('plataforma.Portal', on_delete=models.CASCADE, related_name='comportamentos_leitura')
    noticia = models.ForeignKey('noticias.Noticia', on_delete=models.CASCADE, related_name='comportamentos_leitura')
    dia = models.DateField(db_index=True)
    medidas = models.PositiveIntegerField(default=0)
    segundos = models.PositiveBigIntegerField(default=0)
    engajadas = models.PositiveIntegerField(default=0)
    ate_fim = models.PositiveIntegerField(default=0)

    class Meta:
        app_label = 'plataforma'
        verbose_name = 'Comportamento de leitura'
        verbose_name_plural = 'Comportamento de leitura'
        constraints = [
            models.UniqueConstraint(fields=['portal', 'noticia', 'dia'], name='uniq_comportamento_leitura'),
        ]

    def __str__(self):
        return f'{self.portal_id} {self.noticia_id} {self.dia}'
