"""Blog editorial (/blog/), /sobre/ e política de privacidade: só no domínio principal."""
import json
import re

from django.test import TestCase, override_settings
from django.urls import reverse

from plataforma import blog
from plataforma.models import Portal

CONFIG = dict(
    ALLOWED_HOSTS=['*'], TENANT_COMPAT_FALLBACK=False, TENANT_BASE_DOMAIN='test', DEBUG=False,
    CACHES={'default': {'BACKEND': 'django.core.cache.backends.dummy.DummyCache'}},
)
HOST = {'HTTP_HOST': 'localhost'}


@override_settings(**CONFIG)
class BlogTests(TestCase):
    def test_conteudo_suficiente_e_original(self):
        self.assertGreaterEqual(len(blog.ARTIGOS), 15)
        slugs = [a.slug for a in blog.ARTIGOS]
        self.assertEqual(len(slugs), len(set(slugs)))
        for art in blog.ARTIGOS:
            self.assertIn(art.tema, blog.TEMAS_POR_SLUG, art.slug)
            self.assertGreaterEqual(art.palavras, 800, f'{art.slug} tem {art.palavras} palavras')
            self.assertGreaterEqual(len(blog.corpo_do_artigo(art.slug)['sumario']), 3, art.slug)

    def test_links_internos_apontam_para_artigos_existentes(self):
        for art in blog.ARTIGOS:
            html = blog.corpo_do_artigo(art.slug)['html']
            for destino in re.findall(r'href="/blog/([^/"]+)/"', html):
                self.assertIn(destino, blog.ARTIGOS_POR_SLUG, f'{art.slug} -> {destino}')

    def test_indice_lista_todos_os_artigos(self):
        resp = self.client.get(reverse('blog_index'), **HOST)
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode()
        for art in blog.ARTIGOS:
            self.assertIn(f'href="{art.url}"', html)
        self.assertIn('rel="canonical"', html)

    def test_pagina_de_tema(self):
        resp = self.client.get(reverse('blog_tema', args=['seo']), **HOST)
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode()
        for art in blog.ARTIGOS:
            if art.tema == 'seo':
                self.assertIn(f'href="{art.url}"', html)
        self.assertEqual(self.client.get('/blog/tema/inexistente/', **HOST).status_code, 404)

    def test_cada_artigo_abre_com_json_ld_valido(self):
        for art in blog.ARTIGOS:
            resp = self.client.get(art.url, **HOST)
            self.assertEqual(resp.status_code, 200, art.slug)
            html = resp.content.decode()
            self.assertIn(f'<h1 class="bl-artigo__titulo">', html)
            bloco = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S).group(1)
            dados = json.loads(bloco)
            post = dados['@graph'][0]
            self.assertEqual(post['@type'], 'BlogPosting')
            self.assertEqual(post['headline'], art.titulo)

    def test_artigo_inexistente_404(self):
        self.assertEqual(self.client.get('/blog/nao-existe/', **HOST).status_code, 404)

    def test_blog_nao_existe_dentro_de_portal_cliente(self):
        Portal.objects.create(nome='Diário Teste', slug='diario-teste', status=Portal.STATUS_ATIVO, setup_concluido=True)
        host = {'HTTP_HOST': 'diario-teste.test'}
        self.assertEqual(self.client.get('/blog/', **host).status_code, 404)
        self.assertEqual(self.client.get(blog.ARTIGOS[0].url, **host).status_code, 404)
        # /sobre/ em portal serve a página do próprio portal, nunca a da plataforma.
        resp = self.client.get('/sobre/', **host)
        self.assertEqual(resp.status_code, 200)
        self.assertIn('Diário Teste', resp.content.decode())
        self.assertNotIn('PortalUP — Portal de notícias profissional', resp.content.decode())

    def test_sitemap_do_dominio_principal_inclui_blog(self):
        xml = self.client.get('/sitemap.xml', **HOST).content.decode()
        self.assertIn('/blog/', xml)
        self.assertIn(blog.ARTIGOS[0].url, xml)
        self.assertIn('/privacidade/', xml)

    def test_sitemap_de_portal_cliente_nao_inclui_blog(self):
        Portal.objects.create(nome='Diário Teste', slug='diario-teste', status=Portal.STATUS_ATIVO, setup_concluido=True)
        xml = self.client.get('/sitemap.xml', HTTP_HOST='diario-teste.test').content.decode()
        self.assertNotIn('/blog/', xml)
        self.assertIn('/privacidade/', xml)  # página institucional do próprio portal

    def test_menu_e_rodape_levam_ao_blog(self):
        html = self.client.get(reverse('pagina_contato'), **HOST).content.decode()
        self.assertIn(f'href="{reverse("blog_index")}"', html)
        self.assertIn(f'href="{reverse("pagina_sobre")}"', html)


@override_settings(**CONFIG)
class PrivacidadeTests(TestCase):
    def test_politica_menciona_cookies_de_publicidade_do_google(self):
        resp = self.client.get(reverse('pagina_privacidade'), **HOST)
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode()
        self.assertIn('Google AdSense', html)
        self.assertIn('Fornecedores terceiros, incluindo o Google, usam cookies', html)
        self.assertIn('https://adssettings.google.com/', html)
        self.assertIn('https://policies.google.com/technologies/partner-sites', html)
        self.assertIn('Meta Pixel', html)
        self.assertIn('Kiwify', html)
        self.assertIn('LGPD', html)

    def test_sobre(self):
        resp = self.client.get(reverse('pagina_sobre'), **HOST)
        self.assertEqual(resp.status_code, 200)
        self.assertIn('Quem somos', resp.content.decode())
