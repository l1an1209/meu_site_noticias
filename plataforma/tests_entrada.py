from django.contrib.auth.models import User
from django.test import TestCase, override_settings

from noticias.forms import LoginForm
from plataforma.models import Membership, Portal
from plataforma.services.entrada import url_com_entrada

CONFIG = dict(TENANT_BASE_DOMAIN='portalnoticias.com.br', ALLOWED_HOSTS=['*'])


@override_settings(**CONFIG)
class EntradaPosCadastroTests(TestCase):
    def setUp(self):
        self.portal = Portal.objects.create(
            nome='Entrada', slug='entrada-t', status=Portal.STATUS_ATIVO, setup_concluido=True,
        )
        self.user = User.objects.create_user('maria', 'maria@exemplo.com', 'Senha-forte-123')
        Membership.objects.create(usuario=self.user, portal=self.portal, papel=Membership.PAPEL_ADMIN)
        self.host = {'HTTP_HOST': 'entrada-t.portalnoticias.com.br'}

    def _caminho(self, usuario=None):
        url = url_com_entrada('https://entrada-t.portalnoticias.com.br/app/', usuario or self.user, self.portal)
        return url.replace('https://entrada-t.portalnoticias.com.br', '')

    def test_abre_a_sessao_no_host_do_portal_uma_unica_vez(self):
        caminho = self._caminho()
        self.client.get(caminho, **self.host)
        self.assertEqual(self.client.session['_auth_user_id'], str(self.user.pk))
        self.client.logout()
        self.client.get(caminho, **self.host)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_nao_vale_em_outro_portal(self):
        Portal.objects.create(nome='Outro', slug='outro-t', status=Portal.STATUS_ATIVO, setup_concluido=True)
        self.client.get(self._caminho(), HTTP_HOST='outro-t.portalnoticias.com.br')
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_equipe_da_plataforma_nunca_recebe_token(self):
        chefe = User.objects.create_superuser('chefe', 'chefe@exemplo.com', 'Senha-forte-123')
        self.assertEqual(self._caminho(chefe), '/app/')

    def test_login_aceita_email(self):
        form = LoginForm(data={'username': 'MARIA@exemplo.com', 'password': 'Senha-forte-123'})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.get_user(), self.user)
