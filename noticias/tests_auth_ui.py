"""Telas de autenticação redesenhadas: fluxos completos, segurança e acessibilidade."""
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from plataforma.models import Membership, Portal

User = get_user_model()
CONFIG = dict(
    ALLOWED_HOSTS=['*'], TENANT_COMPAT_FALLBACK=False, TENANT_BASE_DOMAIN='test', DEBUG=False,
    RESEND_API_KEY='', LOGIN_THROTTLE_LIMIT=5,
    CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'auth-ui'}},
)


@override_settings(**CONFIG)
class AuthUITests(TestCase):
    def setUp(self):
        cache.clear()
        self.portal = Portal.objects.create(nome='Portal Auth', slug='portal-auth', status=Portal.STATUS_ATIVO, setup_concluido=True)
        self.user = User.objects.create_user('editora', 'editora@x.test', 'Senha-forte-123')
        Membership.objects.create(usuario=self.user, portal=self.portal, papel=Membership.PAPEL_ADMIN)
        self.host = {'HTTP_HOST': 'portal-auth.test'}

    def test_tela_de_login_acessivel_e_fora_do_indice(self):
        html = self.client.get(reverse('entrar'), **self.host).content.decode()
        self.assertIn('Entrar — PortalUP', html)
        self.assertIn('name="robots" content="noindex, nofollow"', html)
        self.assertIn('for="id_username"', html)
        self.assertIn('autocomplete="current-password"', html)
        self.assertIn('data-au-toggle', html)
        self.assertIn('aria-label="Mostrar senha"', html)
        self.assertIn(reverse('password_reset'), html)
        self.assertIn('Painel de <strong>Portal Auth</strong>', html)
        self.assertNotIn('data-faixa', html)
        self.assertNotIn('bootstrap.min.css', html)

    def test_login_errado_mostra_alerta_sem_vazar_qual_campo(self):
        resp = self.client.post(reverse('entrar'), {'username': 'editora', 'password': 'errada'}, **self.host)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'class="au-alert" role="alert"')
        self.assertNotContains(resp, 'Senha-forte-123')

    def test_login_certo_respeita_next_seguro(self):
        resp = self.client.post(reverse('entrar') + '?next=/app/noticias/', {
            'username': 'editora', 'password': 'Senha-forte-123', 'next': '/app/noticias/',
        }, **self.host)
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp['Location'], '/app/noticias/')

    def test_next_externo_nao_redireciona_para_fora(self):
        resp = self.client.post(reverse('entrar'), {
            'username': 'editora', 'password': 'Senha-forte-123', 'next': 'https://evil.example/',
        }, **self.host)
        self.assertEqual(resp.status_code, 302)
        self.assertNotIn('evil.example', resp['Location'])

    def test_limite_de_tentativas_continua(self):
        status = [
            self.client.post(reverse('entrar'), {'username': 'editora', 'password': 'x'}, **self.host).status_code
            for _ in range(7)
        ]
        self.assertIn(429, status)

    def test_recuperacao_de_senha_de_ponta_a_ponta(self):
        pedido = self.client.get(reverse('password_reset'), **self.host)
        self.assertContains(pedido, 'Esqueci a senha')
        enviado = self.client.post(reverse('password_reset'), {'email': 'editora@x.test'}, **self.host)
        self.assertRedirects(enviado, reverse('password_reset_done'), fetch_redirect_response=False)
        self.assertContains(self.client.get(reverse('password_reset_done'), **self.host), 'Confira seu e-mail')

        uid = urlsafe_base64_encode(force_bytes(self.user.pk))
        token = default_token_generator.make_token(self.user)
        link = self.client.get(reverse('password_reset_confirm', args=[uid, token]), **self.host)
        self.assertEqual(link.status_code, 302)  # Django troca o token pela sessão
        tela = self.client.get(link['Location'], **self.host)
        self.assertContains(tela, 'Definir nova senha')
        self.assertContains(tela, 'data-au-toggle')
        fraca = self.client.post(link['Location'], {'new_password1': '123', 'new_password2': '123'}, **self.host)
        self.assertContains(fraca, 'aria-invalid="true"')
        ok = self.client.post(link['Location'], {'new_password1': 'Nova-senha-987!', 'new_password2': 'Nova-senha-987!'}, **self.host)
        self.assertRedirects(ok, reverse('password_reset_complete'), fetch_redirect_response=False)
        self.assertContains(self.client.get(reverse('password_reset_complete'), **self.host), 'Senha atualizada')
        self.assertTrue(self.client.login(username='editora', password='Nova-senha-987!'))

    def test_link_invalido_oferece_novo_pedido(self):
        uid = urlsafe_base64_encode(force_bytes(self.user.pk))
        resp = self.client.get(reverse('password_reset_confirm', args=[uid, 'token-invalido']), **self.host)
        self.assertContains(resp, 'Link expirado')
        self.assertContains(resp, reverse('password_reset'))

    def test_alterar_senha_logado(self):
        self.client.force_login(self.user)
        tela = self.client.get(reverse('password_change'), **self.host)
        self.assertContains(tela, 'Alterar senha')
        resp = self.client.post(reverse('password_change'), {
            'old_password': 'Senha-forte-123', 'new_password1': 'Outra-senha-555!', 'new_password2': 'Outra-senha-555!',
        }, **self.host)
        self.assertRedirects(resp, reverse('password_change_done'), fetch_redirect_response=False)
        self.assertContains(self.client.get(reverse('password_change_done'), **self.host), 'Senha alterada')

    def test_conta_e_cadastro_no_novo_padrao(self):
        self.client.force_login(self.user)
        conta = self.client.get(reverse('conta'), **self.host)
        self.assertContains(conta, 'au-card')
        self.assertContains(conta, f'action="{reverse("sair")}"')
        self.client.logout()
        cadastro = self.client.get(reverse('cadastro'), **self.host)
        self.assertContains(cadastro, 'au-form')
        # Conta é da plataforma: o cadastro não assume a marca nem as manchetes do portal.
        self.assertNotContains(cadastro, 'Portal Auth')
        self.assertNotContains(cadastro, 'ae--portal')

    def test_login_do_portal_leva_a_marca_e_as_manchetes_do_proprio_portal(self):
        from noticias.models import Noticia
        outro = Portal.objects.create(nome='Outro Portal', slug='outro-portal', status=Portal.STATUS_ATIVO, setup_concluido=True)
        Noticia.all_objects.create(portal=self.portal, titulo='Manchete do Portal Auth', conteudo='x', publicada=True)
        Noticia.all_objects.create(portal=self.portal, titulo='Exclusiva do Portal Auth', conteudo='x', publicada=True, exclusivo_assinantes=True)
        Noticia.all_objects.create(portal=outro, titulo='Manchete de outro portal', conteudo='x', publicada=True)
        html = self.client.get(reverse('entrar'), **self.host).content.decode()
        self.assertIn('A redação do Portal Auth começa aqui.', html)
        self.assertIn('Manchete do Portal Auth', html)
        self.assertNotIn('Exclusiva do Portal Auth', html)
        self.assertNotIn('Manchete de outro portal', html)

    def test_login_da_plataforma_nao_mostra_portal_de_cliente(self):
        from noticias.models import Noticia
        Noticia.all_objects.create(portal=self.portal, titulo='Noticia de cliente', conteudo='x', publicada=True)
        html = self.client.get(reverse('entrar'), HTTP_HOST='localhost').content.decode()
        self.assertIn('A sua redação está a um login de distância.', html)
        self.assertNotIn('Noticia de cliente', html)
