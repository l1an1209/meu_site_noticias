"""Motor de Inteligência Nacional: relatórios automáticos guardados para consulta."""
from django.conf import settings
from django.db import models


class MateriaMotor(models.Model):
    """Dados editoriais de uma matéria produzida pelo motor. O texto vive na NoticiaCentral (Rede)."""

    APROVACAO_PENDENTE = 'pendente'
    APROVACAO_APROVADA = 'aprovada'
    APROVACAO_REJEITADA = 'rejeitada'
    APROVACAO_CHOICES = (
        (APROVACAO_PENDENTE, 'Pendente'),
        (APROVACAO_APROVADA, 'Aprovada'),
        (APROVACAO_REJEITADA, 'Rejeitada'),
    )

    central = models.OneToOneField('plataforma.NoticiaCentral', on_delete=models.CASCADE, related_name='materia_motor')
    uf = models.CharField(max_length=2, db_index=True)
    cidade = models.CharField(max_length=80, blank=True)
    subtitulo = models.CharField(max_length=300, blank=True)
    local_fato = models.CharField(max_length=160, blank=True)
    data_fato = models.DateField(null=True, blank=True)
    fontes = models.JSONField(default=list, help_text='[{nome, url, data, acessivel}] — referências reais.')
    titulo_seo = models.CharField(max_length=70, blank=True)
    meta_descricao = models.CharField(max_length=160, blank=True)
    imagem_sugestao = models.JSONField(default=dict, blank=True, help_text='{descricao, origem_url, licenca}. Nunca anexada sozinha.')
    fatos_confirmados = models.JSONField(default=list, blank=True)
    nao_confirmados = models.JSONField(default=list, blank=True)
    motivo_pauta = models.CharField(max_length=300, blank=True)
    alertas = models.JSONField(default=list, blank=True)
    fonte_conferida = models.BooleanField(default=False, help_text='Servidor abriu a fonte ou o Master conferiu à mão.')
    aprovacao = models.CharField(max_length=10, choices=APROVACAO_CHOICES, default=APROVACAO_PENDENTE, db_index=True)
    motivo_rejeicao = models.CharField(max_length=300, blank=True)
    decidido_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='materias_motor_decididas')
    decidido_em = models.DateTimeField(null=True, blank=True)
    lote = models.DateField(db_index=True)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = 'plataforma'
        ordering = ['uf', '-criado_em']
        verbose_name = 'Matéria do motor'
        verbose_name_plural = 'Matérias do motor'

    def __str__(self):
        return f'{self.uf} {self.central_id}'


class RelatorioMotor(models.Model):
    """Retrato do motor em um dia: radar, aprendizado e sugestões. Só dados do próprio PortalUP."""

    TIPO_DIARIO = 'diario'
    TIPO_SEMANAL = 'semanal'
    TIPO_CHOICES = ((TIPO_DIARIO, 'Diário'), (TIPO_SEMANAL, 'Semanal'))

    tipo = models.CharField(max_length=10, choices=TIPO_CHOICES, default=TIPO_DIARIO)
    dia = models.DateField(db_index=True)
    dados = models.JSONField(default=dict)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        app_label = 'plataforma'
        ordering = ['-dia', '-tipo']
        verbose_name = 'Relatório do motor nacional'
        verbose_name_plural = 'Relatórios do motor nacional'
        constraints = [models.UniqueConstraint(fields=['tipo', 'dia'], name='uniq_relatorio_motor')]

    def __str__(self):
        return f'{self.get_tipo_display()} {self.dia:%d/%m/%Y}'
