from django.core.management.base import BaseCommand

from plataforma.services.rede import publicar_agendadas


class Command(BaseCommand):
    help = (
        'Publica notícias da rede cujo horário agendado já chegou. '
        'Sem Celery: rode este comando no cron se quiser saída no horário.'
    )

    def handle(self, *args, **options):
        total = publicar_agendadas()
        self.stdout.write(self.style.SUCCESS(f'Notícias publicadas: {total}'))
