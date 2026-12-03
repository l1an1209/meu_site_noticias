"""Curtir, comentar e compartilhar abertos ao público (sem cadastro)."""
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from noticias.models import Categoria, Comentario, Curtida, Noticia
from plataforma.models import Plano, Portal

User = get_user_model()
LOCMEM = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'engajamento-tests'}}
LIBERA_TEMPO = mock.patch('noticias.views_engagement.marca_tempo_ok', return_value=True)


@override_settings(ALLOWED_HOSTS=['*'], TENANT_COMPAT_FALLBACK=False, TENANT_BASE_DOMAIN='test', DEBUG=False, CACHES=LOCMEM)
class EngajamentoPublicoTests(TestCase):
    def setUp(self):
        cache.clear()
        plano = Plano.objects.get(codigo='gratuito')
        self.portal = Portal.objects.create(
            nome='Portal Engaja', slug='portal-engaja', status=Portal.STATUS_ATIVO,
            setup_concluido=True, plano=plano,
        )
        cat = Categoria.all_objects.create(portal=self.portal, nome='Cidade', slug='cidade')
        self.n = Noticia.all_objects.create(portal=self.portal, titulo='Matéria aberta', conteudo='Texto da matéria', categoria=cat)
        self.exclusiva = Noticia.all_objects.create(
            portal=self.portal, titulo='Só assinantes', conteudo='Texto', categoria=cat, exclusivo_assinantes=True,
        )
        self.host = {'HTTP_HOST': 'portal-engaja.test'}

    def _like(self, client=None, noticia=None, **extra):
        c = client or self.client
        n = noticia or self.n
        return c.post(reverse('curtir', args=[n.pk]), **self.host, **extra)

    def _comenta(self, client=None, **dados):
        c = client or self.client
        payload = {'nome_visitante': 'Maria', 'texto': 'Ótima matéria, parabéns!', 'website': '', 'tempo': 'x'}
        payload.update(dados)
        return c.post(reverse('comentar', args=[self.n.pk]), payload, **self.host)

    # ------------------------------------------------------------------ curtir
    def test_visitante_curte_sem_login_e_pode_desfazer(self):
        r = self._like(HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {'curtiu': True, 'total': 1})
        self.assertIn('pu_vis', r.cookies)
        self.assertTrue(r.cookies['pu_vis']['httponly'])
        self.assertEqual(Curtida.objects.get().usuario, None)
        r2 = self._like(HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(r2.json(), {'curtiu': False, 'total': 0})

    def test_navegadores_diferentes_somam_curtidas(self):
        from django.test import Client
        self._like(HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        r = self._like(client=Client(), HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(r.json()['total'], 2)

    def test_curtir_sem_ajax_volta_para_a_materia(self):
        r = self._like()
        self.assertEqual(r.status_code, 302)
        self.assertIn(f'/noticia/{self.n.pk}/', r['Location'])

    def test_usuario_logado_continua_curtindo_pela_conta(self):
        u = User.objects.create_user('ana', 'a@a.com', 'senha-forte-123')
        self.client.force_login(u)
        r = self._like(HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertTrue(r.json()['curtiu'])
        self.assertEqual(Curtida.objects.get().usuario, u)
        self.assertNotIn('pu_vis', r.cookies)

    def test_conteudo_exclusivo_nao_recebe_curtida_anonima(self):
        r = self._like(noticia=self.exclusiva, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(r.status_code, 403)
        self.assertEqual(Curtida.objects.count(), 0)

    def test_limite_de_curtidas_por_janela(self):
        for _ in range(60):
            self._like(HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        r = self._like(HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(r.status_code, 429)

    # ---------------------------------------------------------------- comentar
    def test_visitante_comenta_com_nome_sem_cadastro(self):
        with LIBERA_TEMPO:
            r = self._comenta()
        self.assertEqual(r.status_code, 302)
        self.assertIn('#comentarios', r['Location'])
        c = Comentario.objects.get()
        self.assertIsNone(c.usuario)
        self.assertEqual(c.autor_nome, 'Maria')
        self.assertTrue(c.ativo)
        self.assertTrue(c.visitante)

    def test_comentario_aparece_na_pagina_com_o_nome(self):
        with LIBERA_TEMPO:
            self._comenta(nome_visitante='João da Silva')
        html = self.client.get(f'/noticia/{self.n.pk}/', follow=True, **self.host).content.decode()
        self.assertIn('João da Silva', html)
        self.assertIn('Ótima matéria', html)

    def test_pagina_oferece_curtir_comentar_e_compartilhar_sem_login(self):
        html = self.client.get(f'/noticia/{self.n.pk}/', follow=True, **self.host).content.decode()
        self.assertIn('id="formCurtir"', html)
        self.assertIn('name="nome_visitante"', html)
        self.assertIn('action="' + reverse('comentar', args=[self.n.pk]) + '"', html)
        self.assertNotIn('para comentar.', html)
        for rede in ('wa.me', 'facebook.com/sharer', 'twitter.com/intent', 't.me/share', 'mailto:'):
            self.assertIn(rede, html)

    def test_sem_nome_nao_publica(self):
        with LIBERA_TEMPO:
            self._comenta(nome_visitante='')
        self.assertEqual(Comentario.objects.count(), 0)

    def test_comentario_com_link_fica_retido_para_moderacao(self):
        with LIBERA_TEMPO:
            self._comenta(texto='Visite www.golpe.com agora')
        c = Comentario.objects.get()
        self.assertFalse(c.ativo)
        html = self.client.get(f'/noticia/{self.n.pk}/', follow=True, **self.host).content.decode()
        self.assertNotIn('golpe', html)

    def test_campo_armadilha_descarta_robo(self):
        with LIBERA_TEMPO:
            self._comenta(website='http://spam.example')
        self.assertEqual(Comentario.objects.count(), 0)

    def test_envio_rapido_demais_e_recusado(self):
        # Sem o patch: a marca de tempo fictícia 'x' é inválida.
        self._comenta()
        self.assertEqual(Comentario.objects.count(), 0)

    def test_limite_de_comentarios_por_janela(self):
        with LIBERA_TEMPO:
            for i in range(5):
                self._comenta(texto=f'Comentário número {i} bem educado')
            r = self._comenta(texto='Mais um comentário educado')
        self.assertEqual(r.status_code, 429)
        self.assertEqual(Comentario.objects.count(), 5)

    def test_usuario_logado_comenta_pela_conta_sem_nome(self):
        u = User.objects.create_user('bia', 'b@b.com', 'senha-forte-123')
        self.client.force_login(u)
        with LIBERA_TEMPO:
            self._comenta(nome_visitante='')
        c = Comentario.objects.get()
        self.assertEqual(c.usuario, u)
        self.assertEqual(c.autor_nome, 'bia')

    def test_denuncia_conta_uma_vez_por_sessao_e_3_ocultam(self):
        from django.test import Client
        c = Comentario.objects.create(noticia=self.n, nome_visitante='Zé', texto='Texto ofensivo aqui')
        url = reverse('denunciar_comentario', args=[self.n.pk, c.pk])
        self.client.post(url, **self.host)
        self.client.post(url, **self.host)  # mesma sessão: não soma
        c.refresh_from_db()
        self.assertEqual(c.denuncias, 1)
        self.assertTrue(c.ativo)
        for _ in range(2):
            Client().post(url, **self.host)
        c.refresh_from_db()
        self.assertEqual(c.denuncias, 3)
        self.assertFalse(c.ativo)

    def test_conteudo_exclusivo_nao_recebe_comentario_anonimo(self):
        with LIBERA_TEMPO:
            r = self.client.post(
                reverse('comentar', args=[self.exclusiva.pk]),
                {'nome_visitante': 'X', 'texto': 'Comentário válido aqui', 'website': '', 'tempo': 'x'},
                **self.host,
            )
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Comentario.objects.count(), 0)
