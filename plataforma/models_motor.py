"""Motor de Inteligência Nacional: relatórios automáticos guardados para consulta."""
from django.db import models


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
