"""Cria portais da Rede Estadual PortalUP com notícias reais de um lote (JSON).

Uso:
  manage.py criar_portais_estaduais --lote plataforma/rede_estadual/dados/lote_2026-11-29.json \
      --imagens plataforma/rede_estadual/dados/imagens_lote_2026-11-29.json \
      --estados RO,AC --credenciais C:/caminho/credenciais.txt [--confirmo-producao] [--simular]

Segurança: em banco que não seja SQLite exige --confirmo-producao. Nunca altera portal que não
seja da rede estadual. As senhas novas vão só para o arquivo de credenciais (não aparecem na tela).
"""
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import connection

from plataforma.demo_rede import ESTADOS, slug_portal
from plataforma.rede_estadual import MARCA, PortalDeOutroDono, criar_portal


class Command(BaseCommand):
    help = 'Cria portais da Rede Estadual PortalUP a partir de um lote de notícias reais.'

    def add_arguments(self, parser):
        parser.add_argument('--lote', required=True)
        parser.add_argument('--imagens', required=True)
        parser.add_argument('--estados', required=True, help='Siglas separadas por vírgula (ex.: RO,AC).')
        parser.add_argument('--credenciais', required=True, help='Arquivo local onde as senhas novas são anexadas.')
        parser.add_argument('--confirmo-producao', action='store_true')
        parser.add_argument('--simular', action='store_true', help='Só mostra o que faria.')

    def handle(self, *args, **o):
        if connection.vendor != 'sqlite' and not o['confirmo_producao']:
            raise CommandError('Banco de produção: repita com --confirmo-producao.')
        from plataforma.models import Plano, Portal

        lote = json.loads(Path(o['lote']).read_text(encoding='utf-8'))
        imagens = json.loads(Path(o['imagens']).read_text(encoding='utf-8'))
        ufs = [u.strip().upper() for u in o['estados'].split(',') if u.strip()]
        for uf in ufs:
            if uf not in ESTADOS or uf not in lote:
                raise CommandError(f'Estado sem dados no lote: {uf}')

        # Checagem prévia de todos os estados antes de gravar qualquer coisa.
        for uf in ufs:
            p = Portal.objects.filter(slug=slug_portal(uf)).first()
            if p is not None and p.cliente_nome != MARCA:
                raise CommandError(f'{slug_portal(uf)} já existe e não é da {MARCA}. Nada foi alterado.')
        plano = Plano.objects.filter(codigo='premium').first()
        if plano is None:
            raise CommandError('Plano "premium" não encontrado.')

        if o['simular']:
            for uf in ufs:
                existe = Portal.objects.filter(slug=slug_portal(uf)).exists()
                self.stdout.write(f'{uf} {slug_portal(uf)}: {"atualizaria" if existe else "criaria"}, {len(lote[uf])} notícias no lote')
            return

        cred = Path(o['credenciais'])
        cred.parent.mkdir(parents=True, exist_ok=True)
        for uf in ufs:
            try:
                portal, senha, _ = criar_portal(uf, lote[uf], imagens, plano, log=self.stdout.write)
            except PortalDeOutroDono as exc:
                raise CommandError(str(exc))
            if senha:
                with cred.open('a', encoding='utf-8') as arq:
                    arq.write(f'{portal.nome}: usuário redacao-{uf.lower()}  senha {senha}  painel: https://{portal.slug}.<dominio>/app/\n')
        self.stdout.write(self.style.SUCCESS(f'Concluído: {", ".join(ufs)}. Senhas novas (se houver) em {cred}.'))
