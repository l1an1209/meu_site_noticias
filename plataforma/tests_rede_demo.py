"""Rede de demonstração: dados íntegros, criação idempotente, isolamento e travas de segurança."""
import shutil
import tempfile

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.urls import reverse

from noticias.models import Noticia
from plataforma import demo_rede as D
from plataforma import recursos as R
from plataforma.models import Membership, Plano, Portal

MEDIA = tempfile.mkdtemp(prefix='demo-test-media-')
CONFIG = dict(
    ALLOWED_HOSTS=['*'], TENANT_COMPAT_FALLBACK=False, TENANT_BASE_DOMAIN='test', DEBUG=False,
    MEDIA_ROOT=MEDIA,
    CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'demo'}},
)


@override_settings(**CONFIG)
class RedeDemoTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def criar(self, *ufs):
        dados = D.carregar_noticias()
        plano = Plano.objects.get(codigo='premium')
        return [D.criar_portal_estado(uf, dados[uf], plano, log=lambda *_: None)[0] for uf in ufs]

    def test_dados_cobrem_27_estados_com_fonte(self):
        dados = D.carregar_noticias()
        self.assertEqual(set(dados), set(D.ESTADOS))
        self.assertGreaterEqual(sum(len(v) for v in dados.values()), 135)
        for uf, itens in dados.items():
            self.assertGreaterEqual(len(itens), 5, uf)
            for item in itens:
                self.assertTrue(item['url'].startswith('http'), uf)
                self.assertIn(item['categoria'], D.CATEGORIAS)

    def test_piloto_cria_portal_completo_e_idempotente(self):
        ro, = self.criar('RO')
        self.assertEqual(ro.nome, 'Portal Rondônia')
        self.assertEqual(ro.slug, 'portal-rondonia')
        self.assertTrue(ro.logo)
        self.assertEqual(ro.plano.codigo, 'premium')
        self.assertEqual(Noticia.all_objects.filter(portal=ro).count(), 6)
        self.assertFalse(Noticia.all_objects.filter(portal=ro, imagem='').exists())
        self.assertTrue(Membership.objects.filter(portal=ro, usuario__username='redacao-ro').exists())
        self.criar('RO')
        self.assertEqual(Noticia.all_objects.filter(portal=ro).count(), 6)
        self.assertEqual(Portal.objects.filter(slug='portal-rondonia').count(), 1)

    def test_site_publico_isolado_e_com_fonte(self):
        ro, am = self.criar('RO', 'AM')
        n_ro = Noticia.all_objects.filter(portal=ro).first()
        n_am = Noticia.all_objects.filter(portal=am).first()
        host_ro = {'HTTP_HOST': 'portal-rondonia.test'}
        home = self.client.get('/', **host_ro)
        self.assertContains(home, 'Portal Rondônia')
        self.assertNotContains(home, n_am.titulo)
        detalhe = self.client.get(reverse('detalhe', args=[n_ro.pk]), **host_ro)
        self.assertContains(detalhe, 'Fonte original')
        self.assertContains(detalhe, n_ro.fonte_url)
        self.assertEqual(self.client.get(reverse('detalhe', args=[n_am.pk]), **host_ro).status_code, 404)
        palavra = n_am.titulo.split()[0]
        self.assertNotContains(self.client.get('/?q=' + palavra, **host_ro), n_am.titulo)
        self.assertEqual(self.client.get(reverse('noticias_por_categoria', args=['politica']), **host_ro).status_code, 200)

    def test_plano_premium_libera_recursos_e_redacao_so_administra_o_proprio(self):
        ro, am = self.criar('RO', 'AM')
        self.assertTrue(R.tem_recurso(ro, 'dominio_proprio'))
        from django.contrib.auth import get_user_model
        redacao = get_user_model().objects.get(username='redacao-ro')
        self.client.force_login(redacao)
        n_am = Noticia.all_objects.filter(portal=am).first()
        resp = self.client.post(reverse('app_noticia_publicacao', args=[n_am.pk]), {'publicada': '0'}, HTTP_HOST='portal-rondonia.test')
        self.assertEqual(resp.status_code, 404)
        self.assertEqual(self.client.get(reverse('app_noticias'), HTTP_HOST='portal-amazonas.test').status_code in (302, 403), True)

    def test_nao_altera_portal_real_com_mesmo_slug(self):
        Portal.objects.create(nome='Cliente real', slug='portal-acre', cidade='X', estado='AC')
        with self.assertRaises(D.PortalNaoDemo):
            self.criar('AC')
        self.assertEqual(Portal.objects.get(slug='portal-acre').nome, 'Cliente real')

    def test_comando_recusa_banco_que_nao_e_de_demo(self):
        with self.assertRaises(CommandError):
            call_command('criar_rede_demo', '--estados', 'RO', '--credenciais', MEDIA + '/c.txt')
