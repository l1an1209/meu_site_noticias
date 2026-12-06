from django.views.generic import TemplateView

from plataforma.services.inteligencia_geografica import METRICAS, analisar_geografia
from plataforma.views_master import MasterRequiredMixin


class MasterGeografiaView(MasterRequiredMixin, TemplateView):
    """Inteligência Geográfica: oferta, interesse, busca e origem dos leitores por estado, região e município."""

    template_name = 'plataforma/master/geografia.html'
    app_active = 'geografia'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        req = self.request
        dias = req.GET.get('dias') or '30'
        dias = int(dias) if dias.isdigit() else 30
        uf = (req.GET.get('uf') or '').upper()
        metrica = req.GET.get('metrica') or 'por_materia'
        if metrica not in METRICAS:
            metrica = 'por_materia'
        dados = analisar_geografia(dias=dias, uf=uf, usar_cache=req.GET.get('atualizar') != '1')
        for linha in dados['ufs']:
            linha['calor'] = linha['mapa'][metrica]
            linha['valor'] = linha.get(metrica)
        ctx.update(dados)
        ctx.update({'metrica': metrica, 'metrica_nome': METRICAS[metrica]})
        return ctx
