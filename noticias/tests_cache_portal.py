"""Cache da home do jornal não pode vazar lista de um portal para outro."""
from django.core.cache import cache
from django.test import TestCase, override_settings

from noticias.models import Categoria, Noticia
from noticias.utils import cache_key_portal
from plataforma.models import Portal


@override_settings(
    ALLOWED_HOSTS=['*'],
    TENANT_COMPAT_FALLBACK=False,
    DEBUG=False,
    CACHES={
        'default': {
            'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
            'LOCATION': 'isolamento-cache-jornal',
        },
    },
)
class CacheSidebarPorPortalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.portal_a = Portal.objects.create(
            nome='Portal Cache Alfa',
            slug='cache-alfa',
            cidade='Cacoal',
            estado='RO',
            status=Portal.STATUS_ATIVO,
            setup_concluido=True,
        )
        cls.portal_b = Portal.objects.create(
            nome='Portal Cache Beta',
            slug='cache-beta',
            cidade='Vilhena',
            estado='RO',
            status=Portal.STATUS_ATIVO,
            setup_concluido=True,
        )
        cls.cat_a = Categoria.all_objects.create(
            portal=cls.portal_a, nome='Politica Alfa Cache', slug='politica-alfa-cache',
        )
        cls.cat_b = Categoria.all_objects.create(
            portal=cls.portal_b, nome='Esportes Beta Cache', slug='esportes-beta-cache',
        )
        cls.noticia_a = Noticia.all_objects.create(
            portal=cls.portal_a,
            categoria=cls.cat_a,
            titulo='Manchete Alfa Cache',
            conteudo='Texto somente do portal Alfa',
            destaque=True,
            visualizacoes=40,
        )
        cls.noticia_b = Noticia.all_objects.create(
            portal=cls.portal_b,
            categoria=cls.cat_b,
            titulo='Manchete Beta Cache',
            conteudo='Texto somente do portal Beta',
            destaque=True,
            visualizacoes=12,
        )

    def setUp(self):
        cache.clear()

    def _get(self, slug):
        return self.client.get('/', HTTP_HOST=f'{slug}.test')

    def test_chave_inclui_o_id_do_portal(self):
        self.assertIn(f'tenant:{self.portal_a.pk}:', cache_key_portal('categorias_sidebar', self.portal_a))
        self.assertNotEqual(
            cache_key_portal('noticias_populares', self.portal_a),
            cache_key_portal('noticias_populares', self.portal_b),
        )

    def test_cache_global_antigo_nao_aparece_no_outro_portal(self):
        cache.set('categorias_sidebar', [self.cat_a], 300)
        cache.set('noticias_populares', [self.noticia_a], 300)
        cache.set('noticias_destaques_v2', [self.noticia_a], 300)

        resp = self._get('cache-beta')
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Esportes Beta Cache')
        self.assertContains(resp, 'Manchete Beta Cache')
        self.assertNotContains(resp, 'Politica Alfa Cache')
        self.assertNotContains(resp, 'Manchete Alfa Cache')
        self.assertNotContains(resp, 'Texto somente do portal Alfa')

    def test_home_aquecida_de_um_portal_nao_vaza_para_o_outro(self):
        primeiro = self._get('cache-alfa')
        self.assertEqual(primeiro.status_code, 200)
        self.assertContains(primeiro, 'Politica Alfa Cache')
        self.assertContains(primeiro, 'Manchete Alfa Cache')

        categorias_a = cache.get(cache_key_portal('categorias_sidebar', self.portal_a))
        populares_a = cache.get(cache_key_portal('noticias_populares', self.portal_a))
        destaques_a = cache.get(cache_key_portal('noticias_destaques_v2', self.portal_a))
        self.assertEqual([c.pk for c in categorias_a], [self.cat_a.pk])
        self.assertEqual([n.pk for n in populares_a], [self.noticia_a.pk])
        self.assertEqual(destaques_a[0].pk, self.noticia_a.pk)
        self.assertIsNone(cache.get('categorias_sidebar'))
        self.assertIsNone(cache.get('noticias_populares'))
        self.assertIsNone(cache.get('noticias_destaques_v2'))

        segundo = self._get('cache-beta')
        self.assertEqual(segundo.status_code, 200)
        self.assertContains(segundo, 'Esportes Beta Cache')
        self.assertContains(segundo, 'Manchete Beta Cache')
        self.assertNotContains(segundo, 'Politica Alfa Cache')
        self.assertNotContains(segundo, 'Manchete Alfa Cache')
        self.assertNotContains(segundo, 'Texto somente do portal Alfa')

        categorias_b = cache.get(cache_key_portal('categorias_sidebar', self.portal_b))
        populares_b = cache.get(cache_key_portal('noticias_populares', self.portal_b))
        destaques_b = cache.get(cache_key_portal('noticias_destaques_v2', self.portal_b))
        self.assertEqual([c.portal_id for c in categorias_b], [self.portal_b.pk])
        self.assertEqual([n.portal_id for n in populares_b], [self.portal_b.pk])
        self.assertTrue(all(n.portal_id == self.portal_b.pk for n in destaques_b))
        self.assertNotEqual(
            [c.pk for c in categorias_a],
            [c.pk for c in categorias_b],
        )

        de_novo = self._get('cache-alfa')
        self.assertContains(de_novo, 'Politica Alfa Cache')
        self.assertContains(de_novo, 'Manchete Alfa Cache')
        self.assertNotContains(de_novo, 'Esportes Beta Cache')
        self.assertNotContains(de_novo, 'Manchete Beta Cache')
