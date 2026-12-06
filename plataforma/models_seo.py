"""Dados reais vindos do Google (Search Console e GA4). Nada aqui é estimado.

Tabelas só recebem linhas quando `sincronizar_google` roda com credenciais válidas.
"""
from django.db import models


class BuscaDiaria(models.Model):
    """Desempenho orgânico (Search Console) por portal, dia e consulta ou página."""

    TIPO_CONSULTA = 'consulta'
    TIPO_PAGINA = 'pagina'
    TIPO_CHOICES = ((TIPO_CONSULTA, 'Consulta'), (TIPO_PAGINA, 'Página'))

    portal = models.ForeignKey('plataforma.Portal', on_delete=models.CASCADE, related_name='buscas_diarias')
    noticia = models.ForeignKey(
        'noticias.Noticia', on_delete=models.SET_NULL, null=True, blank=True, related_name='buscas_diarias',
    )
    dia = models.DateField(db_index=True)
    tipo = models.CharField(max_length=10, choices=TIPO_CHOICES)
    chave = models.CharField(max_length=500, help_text='Consulta pesquisada ou URL da página.')
    cliques = models.PositiveIntegerField(default=0)
    impressoes = models.PositiveIntegerField(default=0)
    posicao = models.FloatField(default=0)

    class Meta:
        app_label = 'plataforma'
        verbose_name = 'Busca orgânica (Search Console)'
        verbose_name_plural = 'Buscas orgânicas (Search Console)'
        constraints = [
            models.UniqueConstraint(fields=['portal', 'dia', 'tipo', 'chave'], name='uniq_busca_diaria'),
        ]
        indexes = [models.Index(fields=['portal', 'tipo', 'dia'])]

    def __str__(self):
        return f'{self.portal_id} {self.dia} {self.tipo} {self.chave[:40]}'

    @property
    def ctr(self):
        return (self.cliques / self.impressoes) if self.impressoes else 0


class VisitaGA4Diaria(models.Model):
    """Visitantes por portal e dia (GA4, dimensão hostName)."""

    portal = models.ForeignKey('plataforma.Portal', on_delete=models.CASCADE, related_name='visitas_ga4')
    dia = models.DateField(db_index=True)
    usuarios = models.PositiveIntegerField(default=0)
    sessoes = models.PositiveIntegerField(default=0)
    visualizacoes = models.PositiveIntegerField(default=0)
    sessoes_organicas = models.PositiveIntegerField(default=0)

    class Meta:
        app_label = 'plataforma'
        verbose_name = 'Visitas GA4 por dia'
        verbose_name_plural = 'Visitas GA4 por dia'
        constraints = [models.UniqueConstraint(fields=['portal', 'dia'], name='uniq_visita_ga4_dia')]


class VisitaGA4Local(models.Model):
    """Leitores por portal, dia, estado e cidade (GA4, dimensões regionId e city).

    Só totais por lugar, vindos do Google; nada que identifique uma pessoa.
    """

    portal = models.ForeignKey('plataforma.Portal', on_delete=models.CASCADE, related_name='visitas_ga4_local')
    dia = models.DateField(db_index=True)
    uf = models.CharField(max_length=2, blank=True, help_text='Vazio: fora do Brasil ou estado não informado.')
    cidade = models.CharField(max_length=80, blank=True)
    usuarios = models.PositiveIntegerField(default=0)
    sessoes = models.PositiveIntegerField(default=0)
    visualizacoes = models.PositiveIntegerField(default=0)

    class Meta:
        app_label = 'plataforma'
        verbose_name = 'Visitas GA4 por local'
        verbose_name_plural = 'Visitas GA4 por local'
        constraints = [
            models.UniqueConstraint(fields=['portal', 'dia', 'uf', 'cidade'], name='uniq_visita_ga4_local'),
        ]
        indexes = [models.Index(fields=['portal', 'dia'], name='plataforma__ga4loc_idx')]

    def __str__(self):
        return f'{self.portal_id} {self.dia} {self.uf} {self.cidade}'


class InspecaoIndexacao(models.Model):
    """Resultado da URL Inspection API. 'Indexada' só quando o Google confirmar."""

    noticia = models.OneToOneField('noticias.Noticia', on_delete=models.CASCADE, related_name='inspecao_google')
    url = models.URLField(max_length=500)
    veredito = models.CharField(max_length=40, blank=True, help_text='PASS, NEUTRAL, FAIL… (do Google).')
    cobertura = models.CharField(max_length=200, blank=True, help_text='coverageState do Google.')
    estado_indexacao = models.CharField(max_length=60, blank=True, help_text='indexingState do Google.')
    ultimo_rastreio = models.DateTimeField(null=True, blank=True)
    canonical_google = models.URLField(max_length=500, blank=True)
    verificado_em = models.DateTimeField(auto_now=True)

    class Meta:
        app_label = 'plataforma'
        verbose_name = 'Inspeção de indexação'
        verbose_name_plural = 'Inspeções de indexação'

    @property
    def indexada(self):
        return self.veredito == 'PASS'


class SincronizacaoGoogle(models.Model):
    FONTE_GSC = 'search_console'
    FONTE_GA4 = 'ga4'
    FONTE_INSPECAO = 'inspecao'
    FONTE_CHOICES = (
        (FONTE_GSC, 'Search Console'),
        (FONTE_GA4, 'Google Analytics 4'),
        (FONTE_INSPECAO, 'Inspeção de URL'),
    )

    fonte = models.CharField(max_length=20, choices=FONTE_CHOICES, db_index=True)
    iniciado_em = models.DateTimeField(auto_now_add=True)
    concluido_em = models.DateTimeField(null=True, blank=True)
    ok = models.BooleanField(default=False)
    linhas = models.PositiveIntegerField(default=0)
    mensagem = models.TextField(blank=True)

    class Meta:
        app_label = 'plataforma'
        ordering = ['-iniciado_em']
        verbose_name = 'Sincronização com o Google'
        verbose_name_plural = 'Sincronizações com o Google'

    def __str__(self):
        return f'{self.fonte} {self.iniciado_em:%d/%m %H:%M} {"ok" if self.ok else "erro"}'
