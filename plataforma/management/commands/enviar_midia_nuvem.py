"""Copia a mídia do disco local (MEDIA_ROOT) para o armazenamento em nuvem configurado.

Mantém o mesmo nome de cada arquivo, então o banco não muda. Arquivos que já
existem na nuvem são pulados (pode rodar de novo sem duplicar).

Uso:  manage.py enviar_midia_nuvem --simular      (só lista, não envia)
      manage.py enviar_midia_nuvem                (envia)
      manage.py enviar_midia_nuvem --pasta portais/portal-acre
"""
from pathlib import Path

from django.conf import settings
from django.core.files import File
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = 'Envia a mídia do disco local para a nuvem (Cloudinary/S3), mantendo os nomes.'

    def add_arguments(self, parser):
        parser.add_argument('--simular', action='store_true', help='Só lista o que seria enviado.')
        parser.add_argument('--pasta', default='', help='Subpasta de MEDIA_ROOT (ex.: portais/portal-acre).')
        parser.add_argument('--limite', type=int, default=0, help='Máximo de arquivos (0 = todos).')

    def handle(self, *args, **opts):
        if not getattr(settings, 'MIDIA_NA_NUVEM', False):
            raise CommandError('Nenhum armazenamento em nuvem configurado (defina CLOUDINARY_URL).')
        raiz = Path(settings.MEDIA_ROOT)
        base = raiz / opts['pasta'] if opts['pasta'] else raiz
        if not base.is_dir():
            raise CommandError(f'Pasta não encontrada: {base}')

        arquivos = sorted(p for p in base.rglob('*') if p.is_file() and not p.name.startswith('.'))
        if opts['limite']:
            arquivos = arquivos[: opts['limite']]

        # Cloudinary: lista o que já existe em lote (poucas chamadas) em vez de
        # perguntar arquivo por arquivo. Outros backends usam exists().
        listar = getattr(default_storage, 'public_ids_existentes', None)
        existentes = listar() if listar else None

        def ja_existe(nome):
            if existentes is not None:
                return default_storage.public_id(nome) in existentes
            return default_storage.exists(nome)

        enviados = pulados = falhas = 0
        for caminho in arquivos:
            nome = caminho.relative_to(raiz).as_posix()
            try:
                if ja_existe(nome):
                    pulados += 1
                    continue
                if opts['simular']:
                    self.stdout.write(f'enviaria: {nome}')
                    enviados += 1
                    continue
                with caminho.open('rb') as fh:
                    default_storage._save(nome, File(fh, name=nome))
                enviados += 1
                self.stdout.write(f'ok: {nome}')
            except Exception as exc:  # segue com os demais e informa no final
                falhas += 1
                self.stderr.write(f'falhou: {nome}: {exc}')

        verbo = 'seriam enviados' if opts['simular'] else 'enviados'
        self.stdout.write(self.style.SUCCESS(
            f'{len(arquivos)} arquivo(s): {enviados} {verbo}, {pulados} já estavam na nuvem, {falhas} falha(s).'
        ))
