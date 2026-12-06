from django.core.management.base import BaseCommand

from plataforma.services.motor_nacional import gerar_relatorio


class Command(BaseCommand):
    help = 'Gera o relatório diário (e o semanal, às segundas) do Motor de Inteligência Nacional.'

    def add_arguments(self, parser):
        parser.add_argument('--forcar', action='store_true', help='Regera mesmo que o de hoje já exista.')

    def handle(self, *args, **opts):
        criados = gerar_relatorio(forcar=opts['forcar'])
        self.stdout.write(f'{len(criados)} relatório(s) gerado(s).')
