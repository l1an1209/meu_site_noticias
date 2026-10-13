from django.core.management.base import BaseCommand

from plataforma.services.leitura import RETENCAO_DIAS, expirar_leituras


class Command(BaseCommand):
    help = (
        f'Apaga leituras agregadas com mais de {RETENCAO_DIAS} dias. '
        'Não guarda IP. Não mexe no analytics comercial.'
    )

    def add_arguments(self, parser):
        parser.add_argument('--dias', type=int, default=RETENCAO_DIAS)

    def handle(self, *args, **options):
        total = expirar_leituras(options['dias'])
        self.stdout.write(self.style.SUCCESS(f'Leituras apagadas: {total}'))
