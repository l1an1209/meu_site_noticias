"""SEO do portal: canonical próprio, data e 404 sem vazar outro jornal."""
from django.test import TestCase, override_settings
from django.urls import reverse

from noticias.models import Noticia
from plataforma.models import Portal


@override_settings(ALLOWED_HOSTS=['*'], TENANT_COMPAT_FALLBACK=False)
class SeoPortalTests(TestCase):
    def test_canonical_ignora_consulta_e_404_nao_mostra_outro_portal(self):
        a = Portal.objects.create(
            nome='Jornal A', slug='seo-a', cidade='Vilhena', estado='RO',
            status=Portal.STATUS_ATIVO, setup_concluido=True,
        )
        b = Portal.objects.create(
            nome='Jornal B', slug='seo-b', cidade='Cacoal', estado='RO',
            status=Portal.STATUS_ATIVO, setup_concluido=True,
        )
        noticia = Noticia.all_objects.create(
            portal=a, titulo='Ponte de Vilhena', conteudo='Texto da ponte.', resumo='Resumo da ponte.',
        )
        pagina = self.client.get(
            reverse('detalhe', args=[noticia.pk]) + '?utm_source=teste',
            HTTP_HOST='seo-a.test',
        )
        self.assertContains(pagina, 'rel="canonical" href="http://seo-a.test/noticia/%s/"' % noticia.pk)
        self.assertNotContains(pagina, 'utm_source')
        self.assertContains(pagina, 'datePublished')
        self.assertContains(pagina, 'dateModified')
        self.assertContains(pagina, 'Ponte de Vilhena')
        faltou = self.client.get('/noticia/999999/', HTTP_HOST='seo-b.test')
        self.assertEqual(faltou.status_code, 404)
        self.assertNotContains(faltou, 'Ponte de Vilhena', status_code=404)
        self.assertNotContains(faltou, 'Jornal A', status_code=404)
        robots = self.client.get('/robots.txt', HTTP_HOST='seo-a.test')
        self.assertContains(robots, 'Disallow: /master/')
        self.assertContains(robots, 'http://seo-a.test/sitemap.xml')
        self.assertTrue(b.pk)
