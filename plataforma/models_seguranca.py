"""Segundo fator (TOTP) das contas da plataforma."""
from django.conf import settings
from django.db import models


class SegundoFator(models.Model):
    usuario = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='segundo_fator',
    )
    segredo = models.CharField(max_length=64)
    ativo = models.BooleanField(default=False)
    ultimo_contador = models.BigIntegerField(null=True, blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)
    ativado_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        app_label = 'plataforma'
        verbose_name = 'Segundo fator'
        verbose_name_plural = 'Segundos fatores'

    def __str__(self):
        return f'2FA de {self.usuario_id} ({"ativo" if self.ativo else "pendente"})'
