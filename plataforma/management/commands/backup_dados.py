"""Backup lógico da plataforma: JSON compactado de todos os portais.

    py -3 manage.py backup_dados                 # grava em BACKUP_DIR e mantém 14
    py -3 manage.py backup_dados --manter 30
    py -3 manage.py backup_dados --saida C:\\caminho\\arquivo.json.gz

Complementa (não substitui) o backup do provedor do banco. Funciona igual em
SQLite e Postgres porque usa dumpdata. Não inclui sessões, nem o log do admin,
nem a mídia (fotos e vídeos ficam no armazenamento de arquivos).
Restaurar em um banco vazio e já migrado: manage.py loaddata <arquivo>.
"""
import gzip
import io
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.core.management import BaseCommand, call_command

EXCLUIR = ('sessions', 'admin.logentry', 'contenttypes', 'auth.permission')


class Command(BaseCommand):
    help = 'Gera um backup lógico (JSON .gz) de todos os dados da plataforma.'

    def add_arguments(self, parser):
        parser.add_argument('--saida', help='Arquivo de destino (.json.gz). Padrão: BACKUP_DIR/portalup-AAAAmmdd-HHMMSS.json.gz')
        parser.add_argument('--manter', type=int, default=14, help='Quantos backups automáticos manter em BACKUP_DIR.')

    def handle(self, *args, **opts):
        if opts.get('saida'):
            destino = Path(opts['saida'])
        else:
            pasta = Path(settings.BACKUP_DIR)
            destino = pasta / f'portalup-{datetime.now():%Y%m%d-%H%M%S}.json.gz'
        destino.parent.mkdir(parents=True, exist_ok=True)

        buffer = io.StringIO()
        call_command(
            'dumpdata',
            exclude=list(EXCLUIR),
            natural_foreign=True,
            natural_primary=True,
            indent=None,
            stdout=buffer,
        )
        dados = buffer.getvalue().encode('utf-8')
        with gzip.open(destino, 'wb', compresslevel=6) as fh:
            fh.write(dados)
        self.stdout.write(self.style.SUCCESS(
            f'Backup gravado: {destino} ({len(dados) / 1024:.0f} KB sem compressão, '
            f'{destino.stat().st_size / 1024:.0f} KB no disco)'
        ))

        if not opts.get('saida'):
            antigos = sorted(destino.parent.glob('portalup-*.json.gz'))[:-max(opts['manter'], 1)]
            for arquivo in antigos:
                arquivo.unlink(missing_ok=True)
            if antigos:
                self.stdout.write(f'Removidos {len(antigos)} backup(s) antigo(s).')
