from django.shortcuts import render
from django.views import View

from plataforma.services.leitura import painel_leituras
from plataforma.views_master import MasterRequiredMixin


class MasterAudienciaView(MasterRequiredMixin, View):
    app_active = 'audiencia'

    def get(self, request):
        dias = request.GET.get('dias') or '30'
        dias = int(dias) if str(dias).isdigit() else 30
        portal = request.GET.get('portal') or ''
        portal_id = int(portal) if portal.isdigit() else None
        dados = painel_leituras(
            dias=dias,
            portal_id=portal_id,
            cidade=request.GET.get('cidade', ''),
        )
        dados.update({
            'app_active': 'audiencia',
            'is_master_shell': True,
            'cidade': request.GET.get('cidade', ''),
            'portal_escolhido': portal,
        })
        return render(request, 'plataforma/master/audiencia.html', dados)
