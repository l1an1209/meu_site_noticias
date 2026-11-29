"""Cria/atualiza a rede de demonstração (26 estados + DF) em um banco LOCAL separado.

Uso (piloto):   manage.py criar_rede_demo --estados RO --credenciais C:/sites/demo_rede/CREDENCIAIS_DEMO.txt
Uso (todos):    manage.py criar_rede_demo --credenciais C:/sites/demo_rede/CREDENCIAIS_DEMO.txt

Travas: recusa produção, Postgres e qualquer banco cujo caminho não contenha "demo".
Nunca altera portal existente que não seja da demonstração. Não envia e-mail nem cobra nada.
"""
import secrets
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import connection

from plataforma.demo_rede import ESTADOS, PortalNaoDemo, carregar_noticias, criar_portal_estado


class Command(BaseCommand):
    help = 'Cria a rede de demonstração de 27 portais estaduais (somente banco local de demonstração).'

    def add_arguments(self, parser):
        parser.add_argument('--estados', default='', help='UFs separadas por vírgula (padrão: todas).')
        parser.add_argument('--credenciais', required=True, help='Arquivo onde as senhas novas são gravadas.')
        parser.add_argument('--refazer-imagens', action='store_true', help='Gera de novo as artes das notícias.')

    def handle(self, *args, **opts):
        nome_banco = str(settings.DATABASES['default'].get('NAME', ''))
        if getattr(settings, 'PRODUCTION', False):
            raise CommandError('Recusado: PRODUCTION=true.')
        if connection.vendor != 'sqlite' or 'demo' not in nome_banco.lower():
            raise CommandError(f'Recusado: use um banco SQLite local de demonstração (caminho com "demo"). Atual: {nome_banco}')
        media = str(settings.MEDIA_ROOT)
        if 'demo' not in media.lower():
            raise CommandError(f'Recusado: defina MEDIA_ROOT para uma pasta da demonstração. Atual: {media}')

        from plataforma.models import Plano
        plano = Plano.objects.filter(codigo='premium').first()
        if plano is None:
            raise CommandError('Plano "premium" não encontrado. Rode as migrations antes.')

        ufs = [u.strip().upper() for u in opts['estados'].split(',') if u.strip()] or sorted(ESTADOS)
        desconhecidas = [u for u in ufs if u not in ESTADOS]
        if desconhecidas:
            raise CommandError(f'UF desconhecida: {", ".join(desconhecidas)}')
        dados = carregar_noticias()

        credenciais = Path(opts['credenciais'])
        credenciais.parent.mkdir(parents=True, exist_ok=True)
        linhas = []
        User = get_user_model()
        if not User.objects.filter(username='master-demo').exists():
            senha = secrets.token_urlsafe(14)
            User.objects.create_superuser('master-demo', 'master-demo@exemplo.test', senha)
            linhas.append(f'Master (todos os portais): usuário master-demo  senha {senha}')

        erros = 0
        for uf in ufs:
            itens = dados.get(uf) or []
            if len(itens) < 5:
                self.stderr.write(f'{uf}: apenas {len(itens)} notícias no arquivo; pulado.')
                erros += 1
                continue
            try:
                portal, senha = criar_portal_estado(
                    uf, itens, plano, log=self.stdout.write, refazer_imagens=opts['refazer_imagens'],
                )
            except PortalNaoDemo as erro:
                self.stderr.write(str(erro))
                erros += 1
                continue
            if senha:
                linhas.append(f'{portal.nome}: usuário redacao-{uf.lower()}  senha {senha}')

        if linhas:
            with credenciais.open('a', encoding='utf-8') as arq:
                arq.write('\n'.join(linhas) + '\n')
            self.stdout.write(f'Senhas novas gravadas em {credenciais} (não exibidas aqui).')
        self.stdout.write(self.style.SUCCESS(f'Concluído: {len(ufs) - erros} portais, {erros} com problema.'))
