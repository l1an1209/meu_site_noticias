"""SEO dos portais: páginas institucionais, feed RSS, WebSite/SearchAction e sitemap."""
import json
import re

from django.core.cache import cache
from django.test import TestCase, override_settings

from noticias.models import Categoria, Noticia
from plataforma.models import Plano, Portal

LOCMEM = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'seo-portal-tests'}}


@override_settings(ALLOWED_HOSTS=['*'], TENANT_COMPAT_FALLBACK=False, TENANT_BASE_DOMAIN='test', DEBUG=False, CACHES=LOCMEM)
class SeoPortalTests(TestCase):
    def setUp(self):
        cache.clear()
        plano = Plano.objects.get(codigo='gratuito')
        self.portal = Portal.objects.create(
            nome='Portal Seo', slug='portal-seo', status=Portal.STATUS_ATIVO, setup_concluido=True,
            plano=plano, cidade='Salvador', estado='BA', email='redacao@exemplo.com.br',
        )
        cat = Categoria.all_objects.create(portal=self.portal, nome='Cidades', slug='cidades')
        self.n = Noticia.all_objects.create(portal=self.portal, titulo='Matéria de teste', conteudo='Texto', categoria=cat)
        self.host = {'HTTP_HOST': 'portal-seo.test'}

    def test_paginas_institucionais_existem_em_portal(self):
        for url, esperado in (
            ('/sobre/', 'é um portal de notícias'), ('/contato/', 'redacao@exemplo.com.br'),
            ('/expediente/', 'Responsável editorial'), ('/politica-editorial/', 'Correções'),
            ('/privacidade/', 'LGPD'), ('/termos/', 'Comentários'),
        ):
            resp = self.client.get(url, **self.host)
            self.assertEqual(resp.status_code, 200, url)
            html = resp.content.decode()
            self.assertIn(esperado, html, url)
            self.assertIn('Portal Seo', html)
            self.assertIn('index, follow', html)

    def test_rodape_linka_as_paginas(self):
        html = self.client.get('/', **self.host).content.decode()
        for url in ('/sobre/', '/contato/', '/expediente/', '/politica-editorial/', '/privacidade/', '/termos/'):
            self.assertIn(f'href="{url}"', html)

    def test_feed_rss_valido_e_descoberta(self):
        resp = self.client.get('/feed/', **self.host)
        self.assertEqual(resp.status_code, 200)
        self.assertIn('rss', resp['Content-Type'])
        xml = resp.content.decode()
        self.assertIn('<title>Portal Seo</title>', xml)
        self.assertIn('Matéria de teste', xml)
        self.assertIn(f'http://portal-seo.test/noticia/{self.n.pk}/', xml)
        home = self.client.get('/', **self.host).content.decode()
        self.assertIn('application/rss+xml', home)
        self.assertIn('href="/feed/"', home)

    def test_feed_nao_vaza_exclusivo_nem_outro_portal(self):
        outro = Portal.objects.create(nome='Outro', slug='outro-seo', status=Portal.STATUS_ATIVO, setup_concluido=True,
                                      plano=Plano.objects.get(codigo='gratuito'))
        Noticia.all_objects.create(portal=outro, titulo='Do vizinho', conteudo='x')
        Noticia.all_objects.create(portal=self.portal, titulo='So assinantes', conteudo='x', exclusivo_assinantes=True)
        xml = self.client.get('/feed/', **self.host).content.decode()
        self.assertNotIn('Do vizinho', xml)
        self.assertNotIn('So assinantes', xml)

    def test_home_tem_website_searchaction_e_sinais_editoriais(self):
        html = self.client.get('/', **self.host).content.decode()
        blocos = [json.loads(b) for b in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)]
        tipos = {b.get('@type') for b in blocos}
        self.assertIn('WebSite', tipos)
        self.assertIn('NewsMediaOrganization', tipos)
        site = next(b for b in blocos if b.get('@type') == 'WebSite')
        self.assertEqual(site['potentialAction']['@type'], 'SearchAction')
        org = next(b for b in blocos if b.get('@type') == 'NewsMediaOrganization')
        self.assertTrue(org['publishingPrinciples'].endswith('/politica-editorial/'))
        self.assertTrue(org['masthead'].endswith('/expediente/'))

    def test_sitemap_inclui_paginas_institucionais_so_no_portal(self):
        xml = self.client.get('/sitemap.xml', **self.host).content.decode()
        for url in ('/sobre/', '/expediente/', '/politica-editorial/', '/privacidade/'):
            self.assertIn(url, xml)
