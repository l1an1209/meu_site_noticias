"""Publicar / despublicar sem excluir: some do site inteiro, fica no painel."""
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from noticias.models import Categoria, Noticia
from plataforma.models import Membership, Portal

User = get_user_model()
CONFIG = dict(
    ALLOWED_HOSTS=['*'], TENANT_COMPAT_FALLBACK=False, TENANT_BASE_DOMAIN='test', DEBUG=False,
    CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'pub'}},
)


@override_settings(**CONFIG)
class PublicacaoTests(TestCase):
    def setUp(self):
        cache.clear()
        self.a = Portal.objects.create(nome='Portal A', slug='pub-a', cidade='X', estado='RO', setup_concluido=True)
        self.b = Portal.objects.create(nome='Portal B', slug='pub-b', cidade='Y', estado='AM', setup_concluido=True)
        self.cat = Categoria.all_objects.create(portal=self.a, nome='Cidades', slug='cidades')
        self.n = Noticia.all_objects.create(portal=self.a, titulo='Manchete Visivel Unica', conteudo='Texto zebra', categoria=self.cat)
        self.outra = Noticia.all_objects.create(portal=self.b, titulo='Do outro estado', conteudo='x')
        self.admin = User.objects.create_user('pub-admin', 'p@x.test', 'senha-forte-123')
        Membership.objects.create(usuario=self.admin, portal=self.a, papel=Membership.PAPEL_ADMIN)
        self.host = {'HTTP_HOST': 'pub-a.test'}

    def test_despublicar_tira_do_site_e_mantem_no_painel(self):
        self.client.force_login(self.admin)
        resp = self.client.post(reverse('app_noticia_publicacao', args=[self.n.pk]), {'publicada': '0'}, **self.host)
        self.assertRedirects(resp, reverse('app_noticias'), fetch_redirect_response=False)
        self.n.refresh_from_db()
        self.assertFalse(self.n.publicada)
        self.client.logout()
        self.assertEqual(self.client.get(reverse('detalhe', args=[self.n.pk]), **self.host).status_code, 404)
        self.assertNotContains(self.client.get('/', **self.host), 'Manchete Visivel Unica')
        self.assertNotContains(self.client.get('/?q=zebra', **self.host), 'Manchete Visivel Unica')
        self.assertNotContains(self.client.get(reverse('noticias_por_categoria', args=['cidades']), **self.host), 'Manchete Visivel Unica')
        self.assertNotContains(self.client.get(reverse('faixa_json'), **self.host), 'Manchete Visivel Unica')
        self.assertNotContains(self.client.get('/sitemap.xml', **self.host), f'/noticia/{self.n.pk}/')
        self.client.force_login(self.admin)
        painel = self.client.get(reverse('app_noticias'), **self.host)
        self.assertContains(painel, 'Manchete Visivel Unica')
        self.assertContains(painel, 'Fora do ar')
        self.client.post(reverse('app_noticia_publicacao', args=[self.n.pk]), {'publicada': '1'}, **self.host)
        self.client.logout()
        self.assertEqual(self.client.get(reverse('detalhe', args=[self.n.pk]), **self.host).status_code, 200)

    def test_formulario_sem_o_campo_mantem_publicada_e_com_o_campo_respeita(self):
        self.client.force_login(self.admin)
        base = {'titulo': 'Via integração', 'conteudo': 'Texto', 'autor': 'Redação', 'categoria': self.cat.pk}
        self.client.post(reverse('app_noticia_nova'), base, **self.host)
        self.assertTrue(Noticia.all_objects.get(titulo='Via integração').publicada)
        self.client.post(reverse('app_noticia_nova'), {**base, 'titulo': 'Guardada', 'publicada_campo': '1'}, **self.host)
        self.assertFalse(Noticia.all_objects.get(titulo='Guardada').publicada)
        n = Noticia.all_objects.get(titulo='Guardada')
        self.client.post(reverse('app_noticia_editar', args=[n.pk]), {**base, 'titulo': 'Guardada'}, **self.host)
        n.refresh_from_db()
        self.assertFalse(n.publicada)  # edição sem o campo não republica por acidente

    def test_nao_mexe_em_noticia_de_outro_portal(self):
        self.client.force_login(self.admin)
        resp = self.client.post(reverse('app_noticia_publicacao', args=[self.outra.pk]), {'publicada': '0'}, **self.host)
        self.assertEqual(resp.status_code, 404)
        self.outra.refresh_from_db()
        self.assertTrue(self.outra.publicada)

    def test_visitante_nao_despublica(self):
        resp = self.client.post(reverse('app_noticia_publicacao', args=[self.n.pk]), {'publicada': '0'}, **self.host)
        self.assertEqual(resp.status_code, 302)
        self.n.refresh_from_db()
        self.assertTrue(self.n.publicada)
