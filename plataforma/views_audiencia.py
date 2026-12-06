from django.views.generic import TemplateView

from plataforma.models import Portal
from plataforma.services.inteligencia_audiencia import analisar_audiencia
from plataforma.services.leitura import painel_leituras
from plataforma.views_master import MasterRequiredMixin


class MasterAudienciaView(MasterRequiredMixin, TemplateView):
    """Leituras dos portais. Usa o contexto padrão do Master (alertas e atendimento no topo)."""

    template_name = 'plataforma/master/audiencia.html'
    app_active = 'audiencia'

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        request = self.request
        dias = request.GET.get('dias') or '30'
        dias = int(dias) if str(dias).isdigit() else 30
        portal = request.GET.get('portal') or ''
        portal_id = int(portal) if portal.isdigit() else None
        dados = painel_leituras(
            dias=dias,
            portal_id=portal_id,
            cidade=request.GET.get('cidade', ''),
        )
        ctx.update(dados)
        ctx['analise'] = analisar_audiencia(dias=dias, portal_id=portal_id, cidade=request.GET.get('cidade', ''))
        ctx.update({
            'cidade': request.GET.get('cidade', ''),
            'portal_escolhido': portal,
            'portais_filtro': Portal.objects.order_by('nome').only('id', 'nome', 'estado'),
            'grafico_dia': {
                'labels': [item['dia'].strftime('%d/%m') for item in dados['por_dia']],
                'series': [
                    {'label': 'Visualizações', 'data': [item['visualizacoes'] or 0 for item in dados['por_dia']]},
                    {'label': 'Visitas', 'data': [item['visitas'] or 0 for item in dados['por_dia']]},
                ],
            },
            'max_portal': max((p['visualizacoes'] or 0 for p in dados['por_portal']), default=0),
            'max_noticia': max((n['visualizacoes'] or 0 for n in dados['top_noticias']), default=0),
            'max_origem': max((o['visualizacoes'] or 0 for o in dados['por_origem']), default=0),
            'max_disp': max((d['visualizacoes'] or 0 for d in dados['por_dispositivo']), default=0),
        })
        return ctx
