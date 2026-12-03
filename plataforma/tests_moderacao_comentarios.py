"""Moderação de comentários no painel /app/: isolamento por portal e papéis."""
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from noticias.models import Categoria, Comentario, Noticia
from plataforma.models import Membership, Plano, Portal

User = get_user_model()


@override_settings(
    ALLOWED_HOSTS=['*'], TENANT_COMPAT_FALLBACK=False, TENANT_BASE_DOMAIN='test', DEBUG=False,
    CACHES={'default': {'BACKEND': 'django.core.cache.backends.dummy.DummyCache'}},
)
class ModeracaoComentariosTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        plano = Plano.objects.get(codigo='gratuito')
        mk = lambda slug: Portal.objects.create(
            nome=slug, slug=slug, status=Portal.STATUS_ATIVO, setup_concluido=True, plano=plano)
        cls.a, cls.b = mk('mod-a'), mk('mod-b')
        cat_a = Categoria.all_objects.create(portal=cls.a, nome='G', slug='g')
        cat_b = Categoria.all_objects.create(portal=cls.b, nome='G', slug='g')
        na = Noticia.all_objects.create(portal=cls.a, categoria=cat_a, titulo='NA', conteudo='x')
        nb = Noticia.all_objects.create(portal=cls.b, categoria=cat_b, titulo='NB', conteudo='x')
        cls.ca = Comentario.objects.create(noticia=na, usuario=None, nome_visitante='Ana', texto='retido A', ativo=False)
        cls.cb = Comentario.objects.create(noticia=nb, usuario=None, nome_visitante='Beto', texto='retido B', ativo=False)
        cls.admin = User.objects.create_user('adm-a', 'a@a.com', 'senha-forte-123')
        Membership.objects.create(usuario=cls.admin, portal=cls.a, papel=Membership.PAPEL_ADMIN)
        cls.autor = User.objects.create_user('aut-a', 'b@a.com', 'senha-forte-123')
        Membership.objects.create(usuario=cls.autor, portal=cls.a, papel=Membership.PAPEL_AUTOR)

    host = {'HTTP_HOST': 'mod-a.test'}

    def test_lista_so_comentarios_do_proprio_portal(self):
        self.client.force_login(self.admin)
        html = self.client.get(reverse('app_comentarios'), **self.host).content.decode()
        self.assertIn('retido A', html)
        self.assertNotIn('retido B', html)

    def test_aprovar_publica(self):
        self.client.force_login(self.admin)
        r = self.client.post(reverse('app_comentario_acao', args=[self.ca.pk, 'aprovar']), **self.host)
        self.assertEqual(r.status_code, 302)
        self.ca.refresh_from_db()
        self.assertTrue(self.ca.ativo)

    def test_nao_modera_comentario_de_outro_portal(self):
        self.client.force_login(self.admin)
        r = self.client.post(reverse('app_comentario_acao', args=[self.cb.pk, 'excluir']), **self.host)
        self.assertEqual(r.status_code, 404)
        self.assertTrue(Comentario.objects.filter(pk=self.cb.pk).exists())

    def test_acao_invalida_404(self):
        self.client.force_login(self.admin)
        r = self.client.post(reverse('app_comentario_acao', args=[self.ca.pk, 'xyz']), **self.host)
        self.assertEqual(r.status_code, 404)

    def test_excluir(self):
        self.client.force_login(self.admin)
        self.client.post(reverse('app_comentario_acao', args=[self.ca.pk, 'excluir']), **self.host)
        self.assertFalse(Comentario.objects.filter(pk=self.ca.pk).exists())

    def test_autor_sem_permissao_e_anonimo_barrado(self):
        url = reverse('app_comentario_acao', args=[self.ca.pk, 'aprovar'])
        self.assertIn(self.client.post(url, **self.host).status_code, (302, 403))
        self.client.force_login(self.autor)
        r = self.client.post(url, **self.host)
        self.assertNotEqual(r.status_code, 200)
        self.ca.refresh_from_db()
        self.assertFalse(self.ca.ativo)
