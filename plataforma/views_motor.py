from django.views.generic import TemplateView

from plataforma.models_motor import RelatorioMotor
from plataforma.services.motor_nacional import etapas_do_fluxo, gerar_relatorio, montar
from plataforma.views_master import MasterRequiredMixin


class MasterMotorView(MasterRequiredMixin, TemplateView):
    """Motor de Inteligência Nacional: radar do dia, aprendizado, distribuição sugerida e relatórios."""

    template_name = 'plataforma/master/motor.html'
    app_active = 'motor'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        req = self.request
        try:
            gerar_relatorio(forcar=req.GET.get('atualizar') == '1')
        except Exception:
            pass
        historico = list(RelatorioMotor.objects.order_by('-dia', '-tipo')[:30])
        escolhido = None
        pk = req.GET.get('relatorio', '')
        if pk.isdigit():
            escolhido = next((r for r in historico if r.pk == int(pk)), None)
        if escolhido is None:
            escolhido = next((r for r in historico if r.tipo == RelatorioMotor.TIPO_DIARIO), None)
        dados = escolhido.dados if escolhido else montar()
        ctx.update({'dados': dados, 'relatorio': escolhido, 'historico': historico, 'etapas': etapas_do_fluxo()})
        return ctx
