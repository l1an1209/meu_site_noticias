"""Sincroniza Search Console, inspeção de indexação e GA4 (rotina diária).

Uso: manage.py sincronizar_google [--dias 7] [--inspecoes 200] [--diagnostico]
Sem credenciais, só informa o que falta (nada é simulado).
"""
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = 'Busca dados reais do Google (Search Console, URL Inspection e GA4) para o PortalUP Intelligence.'

    def add_arguments(self, parser):
        parser.add_argument('--dias', type=int, default=7)
        parser.add_argument('--inspecoes', type=int, default=200)
        parser.add_argument('--diagnostico', action='store_true', help='Só mostra o que está configurado.')

    def handle(self, *args, **o):
        from plataforma.seo.google import diagnostico, sincronizar_tudo

        diag = diagnostico()
        for item in diag['itens']:
            marca = 'OK   ' if item['ok'] else 'FALTA'
            self.stdout.write(f'{marca} {item["nome"]}: {item["detalhe"]}')
        if o['diagnostico']:
            return
        if not (diag['gsc_pronto'] or diag['ga4_pronto']):
            self.stdout.write(self.style.WARNING('Nada a sincronizar: configure as credenciais acima.'))
            return
        for r in sincronizar_tudo(dias=o['dias'], inspecoes=o['inspecoes']):
            if isinstance(r, dict):
                self.stdout.write(self.style.ERROR(f'{r["fonte"]}: {r["mensagem"]}'))
                continue
            estilo = self.style.SUCCESS if r.ok else self.style.ERROR
            self.stdout.write(estilo(f'{r.get_fonte_display()}: {r.mensagem}'))
