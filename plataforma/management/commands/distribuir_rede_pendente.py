from django.core.management.base import BaseCommand

from plataforma.services.rede import processar_pendentes


class Command(BaseCommand):
    help = (
        'Continua distribuições que a página deixou pendentes. '
        'Uma transação por portal. Rode de novo se o processo for interrompido. '
        'Não há fila: centenas cabem aqui; milhares com capa pesada pedem um lote '
        'agendado ou, no futuro, uma fila que o projeto ainda não tem.'
    )

    def handle(self, *args, **options):
        total = processar_pendentes()
        self.stdout.write(self.style.SUCCESS(f'Distribuições processadas: {total}'))
