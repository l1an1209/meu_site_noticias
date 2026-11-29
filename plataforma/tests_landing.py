"""Landing comercial: conteúdo verdadeiro, imagens reais, SEO e acessibilidade."""
import json
import re

from django.contrib.staticfiles import finders
from django.test import TestCase, override_settings
from django.urls import reverse

from noticias.models import Categoria, Noticia
from plataforma.models import Plano, Portal
from plataforma.recursos import CATALOGO, plano_minimo_com

CONFIG = dict(ALLOWED_HOSTS=['*'], TENANT_COMPAT_FALLBACK=False, TENANT_BASE_DOMAIN='test', DEBUG=False,
              CACHES={'default': {'BACKEND': 'django.core.cache.backends.dummy.DummyCache'}})
IMAGENS = (
    'portal-regional.webp', 'portal-editorial.webp', 'portal-revista.webp', 'portal-agil.webp',
    'painel.webp', 'painel-audiencia.webp', 'painel-personalizacao.webp',
)


@override_settings(**CONFIG)
class LandingTests(TestCase):
    def setUp(self):
        self.html = self.client.get('/', HTTP_HOST='localhost').content.decode()

    def test_usa_telas_reais_que_existem_e_tem_alt(self):
        for nome in IMAGENS:
            self.assertIn(f'img/landing/{nome}', self.html)
            self.assertIsNotNone(finders.find(f'img/landing/{nome}'), nome)
        for tag in re.findall(r'<img [^>]*img/landing[^>]*>', self.html):
            self.assertRegex(tag, r'alt="[^"]+"')
            self.assertRegex(tag, r'width="\d+" height="\d+"')
        self.assertIn('Telas reais', self.html)

    def test_cta_e_analytics_preservados(self):
        self.assertIn('data-pup-event="click_subscribe"', self.html)
        self.assertIn('data-pup-event="click_plan"', self.html)
        for codigo in ('basico', 'profissional', 'premium'):
            self.assertIn(reverse('pagina_checkout_plano', args=[codigo]), self.html)
        self.assertIn('saas-analytics.js', self.html)
        self.assertIn('fbevents.js', self.html)

    def test_planos_e_recursos_vem_do_banco_e_do_catalogo(self):
        for plano in Plano.objects.filter(ativo=True, exibir_na_vitrine=True).exclude(codigo='inicial'):
            self.assertIn(f'>{plano.nome}</h3>', self.html)
        self.assertNotIn('id="plano-gratuito"', self.html)
        for recurso in CATALOGO:
            self.assertIn(recurso.nome, self.html)
        self.assertRegex(self.html, rf'(A partir|Exclusivo) do {plano_minimo_com("dominio_proprio").nome}')

    def test_seo_basico(self):
        self.assertIn('<link rel="canonical"', self.html)
        self.assertIn('property="og:image"', self.html)
        self.assertEqual(self.html.count('<h1'), 1)
        bloco = re.search(r'<script type="application/ld\+json">(.*?)</script>', self.html, re.S).group(1)
        dados = json.loads(bloco)
        self.assertEqual(dados['@type'], 'SoftwareApplication')
        precos = {o['name']: o['price'] for o in dados['offers']}
        self.assertEqual(precos['Pro'], '49.90')

    def test_acessibilidade(self):
        self.assertIn('class="lp-skip" href="#conteudo"', self.html)
        self.assertIn('<main id="conteudo">', self.html)
        self.assertIn('role="tablist"', self.html)
        self.assertEqual(self.html.count('role="tab"'), 4)
        self.assertIn('aria-controls="lpMenu"', self.html)

    def test_leve_e_sem_promessas_inventadas(self):
        self.assertNotIn('bootstrap.min.css', self.html)
        self.assertNotIn('font-awesome', self.html)
        for proibido in ('depoimento', 'clientes satisfeitos', 'garantido', '+ de'):
            self.assertNotIn(proibido, self.html.lower())

    def test_portal_do_cliente_nao_serve_a_landing(self):
        portal = Portal.objects.create(nome='Portal T', slug='portal-t', status=Portal.STATUS_ATIVO, setup_concluido=True)
        resp = self.client.get('/', HTTP_HOST='portal-t.test')
        self.assertNotContains(resp, 'lp-hero')


@override_settings(**CONFIG)
class FaixaForaDasTelasDeContaTests(TestCase):
    def test_login_e_cadastro_sem_faixa(self):
        portal = Portal.objects.create(nome='Portal F', slug='portal-f', status=Portal.STATUS_ATIVO, setup_concluido=True)
        cat = Categoria.all_objects.create(portal=portal, nome='Geral', slug='geral')
        Noticia.all_objects.create(portal=portal, titulo='Manchete', conteudo='x', categoria=cat)
        host = {'HTTP_HOST': 'portal-f.test'}
        self.assertContains(self.client.get('/', **host), 'data-faixa')
        for nome in ('entrar', 'cadastro', 'password_reset'):
            self.assertNotContains(self.client.get(reverse(nome), **host), 'data-faixa', msg_prefix=nome)
