"""Rede estadual de produção: cria só portais próprios, não duplica e não toca portais de clientes."""
import json
import tempfile
from io import StringIO
from pathlib import Path
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings

from noticias.models import Noticia
from plataforma.models import Plano, Portal
from plataforma.rede_estadual import MARCA

_MEDIA = tempfile.mkdtemp()
LOTE = {
    'RO': [
        {'titulo': 'Notícia A', 'resumo': 'Resumo A', 'texto': 'Texto A.', 'categoria': 'Cidades',
         'fonte': 'Fonte A', 'data': '2026-11-28', 'url': 'https://exemplo.test/a', 'imagem_busca': 'x'},
        {'titulo': 'Notícia B', 'resumo': 'Resumo B', 'texto': 'Texto B.', 'categoria': 'Esporte',
         'fonte': 'Fonte B', 'data': '2026-11-27', 'url': 'https://exemplo.test/b', 'imagem_busca': 'y'},
    ],
}
IMAGENS = {
    'https://exemplo.test/a': {'imagem_url': 'https://upload.test/a.jpg', 'imagem_autor': 'Autor', 'imagem_licenca': 'CC BY 4.0',
                               'imagem_pagina': 'https://commons.test/a', 'arquivo': 'File:Porto Velho.jpg'},
    'https://exemplo.test/b': None,
}


def _jpeg(*_a, **_k):
    from PIL import Image
    import io
    buf = io.BytesIO()
    Image.new('RGB', (1200, 675), (10, 110, 60)).save(buf, 'JPEG', quality=95)
    return buf.getvalue() + b'0' * 6000


@override_settings(MEDIA_ROOT=_MEDIA)
class RedeEstadualTests(TestCase):
    def setUp(self):
        Plano.objects.get_or_create(codigo='premium', defaults={'nome': 'Premium'})
        self.dir = Path(tempfile.mkdtemp())
        (self.dir / 'lote.json').write_text(json.dumps(LOTE), encoding='utf-8')
        (self.dir / 'img.json').write_text(json.dumps(IMAGENS), encoding='utf-8')

    def rodar(self, **extra):
        out = StringIO()
        with mock.patch('plataforma.rede_estadual.baixar_imagem', side_effect=_jpeg):
            call_command('criar_portais_estaduais', lote=str(self.dir / 'lote.json'), imagens=str(self.dir / 'img.json'),
                         estados='RO', credenciais=str(self.dir / 'cred.txt'), stdout=out, **extra)
        return out.getvalue()

    def test_cria_portal_noticias_e_credito_da_imagem(self):
        saida = self.rodar()
        p = Portal.objects.get(slug='portal-rondonia')
        self.assertEqual(p.cliente_nome, MARCA)
        self.assertEqual(p.estado, 'RO')
        ns = Noticia.all_objects.filter(portal=p).order_by('fonte_url')
        self.assertEqual(ns.count(), 2)
        a = ns[0]
        self.assertTrue(a.imagem)
        self.assertIn('Com informações de Fonte A.', a.conteudo)
        self.assertIn('Autor, CC BY 4.0, via Wikimedia Commons', a.conteudo)
        self.assertEqual(a.fonte_url, 'https://exemplo.test/a')
        self.assertFalse(ns[1].imagem)
        senha = (self.dir / 'cred.txt').read_text(encoding='utf-8')
        self.assertIn('redacao-ro', senha)
        self.assertNotIn('senha', saida.lower().replace('senhas novas', ''))  # senha não vai para a tela

    def test_rodar_de_novo_nao_duplica(self):
        self.rodar()
        self.rodar()
        self.assertEqual(Noticia.all_objects.filter(portal__slug='portal-rondonia').count(), 2)

    def test_rodar_de_novo_completa_imagem_que_falhou(self):
        out = StringIO()
        args = dict(lote=str(self.dir / 'lote.json'), imagens=str(self.dir / 'img.json'),
                    estados='RO', credenciais=str(self.dir / 'cred.txt'), stdout=out)
        with mock.patch('plataforma.rede_estadual.baixar_imagem', side_effect=OSError('limite')):
            call_command('criar_portais_estaduais', **args)
        a = Noticia.all_objects.get(fonte_url='https://exemplo.test/a')
        self.assertFalse(a.imagem)
        self.rodar()
        a.refresh_from_db()
        self.assertTrue(a.imagem)
        self.assertEqual(Noticia.all_objects.filter(portal__slug='portal-rondonia').count(), 2)

    def test_nao_toca_portal_de_cliente_com_mesmo_endereco(self):
        cliente = Portal.objects.create(slug='portal-rondonia', nome='Cliente', cliente_nome='Fulano')
        with self.assertRaises(CommandError):
            self.rodar()
        cliente.refresh_from_db()
        self.assertEqual(cliente.nome, 'Cliente')
        self.assertEqual(Noticia.all_objects.filter(portal=cliente).count(), 0)

    def test_simular_nao_grava(self):
        self.rodar(simular=True)
        self.assertFalse(Portal.objects.filter(slug='portal-rondonia').exists())

    def test_lote_real_e_valido(self):
        base = Path(__file__).resolve().parent / 'rede_estadual' / 'dados'
        lote = json.loads((base / 'lote_2026-11-29.json').read_text(encoding='utf-8'))
        imgs = json.loads((base / 'imagens_lote_2026-11-29.json').read_text(encoding='utf-8'))
        from plataforma.demo_rede import CATEGORIAS
        self.assertEqual(len(lote), 10)
        for uf, itens in lote.items():
            self.assertGreaterEqual(len(itens), 4, uf)
            for it in itens:
                self.assertIn(it['categoria'], CATEGORIAS)
                self.assertTrue(it['url'].startswith('http'))
                self.assertLessEqual(len(it['titulo']), 200)
                self.assertLessEqual(len(it['resumo']), 300)
                self.assertIsNotNone(imgs.get(it['url']), it['url'])
