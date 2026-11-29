"""Recursos por plano (entitlements): o que é do plano superior não vaza para o inferior."""
from types import SimpleNamespace
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from noticias.models import Categoria, Noticia
from plataforma import recursos as R
from plataforma.models import Membership, Plano, Portal

User = get_user_model()

CONFIG = dict(
    ALLOWED_HOSTS=['*'],
    TENANT_COMPAT_FALLBACK=False,
    TENANT_BASE_DOMAIN='test',
    DEBUG=False,
    CACHES={'default': {'BACKEND': 'django.core.cache.backends.dummy.DummyCache'}},
)


class BaseRecursos(TestCase):
    def novo_portal(self, slug, codigo_plano=None, **extra):
        plano = Plano.objects.get(codigo=codigo_plano) if codigo_plano else None
        portal = Portal.objects.create(
            nome=f'Portal {slug}', slug=slug, cidade='Cacoal', estado='RO',
            status=Portal.STATUS_ATIVO, setup_concluido=True, plano=plano, **extra,
        )
        Categoria.all_objects.create(portal=portal, nome='Geral', slug='geral')
        return portal

    def dono(self, portal, username=None):
        user = User.objects.create_user(username or f'dono-{portal.slug}', f'{portal.slug}@x.test', 'senha-forte-123')
        Membership.objects.create(usuario=user, portal=portal, papel=Membership.PAPEL_ADMIN)
        return user

    def host(self, portal):
        return {'HTTP_HOST': f'{portal.slug}.test'}


@override_settings(**CONFIG)
class CatalogoTests(BaseRecursos):
    def test_migration_preenche_recursos_crescentes(self):
        gratis = R.recursos_do_plano(Plano.objects.get(codigo='gratuito'))
        start = R.recursos_do_plano(Plano.objects.get(codigo='basico'))
        pro = R.recursos_do_plano(Plano.objects.get(codigo='profissional'))
        premium = R.recursos_do_plano(Plano.objects.get(codigo='premium'))
        self.assertEqual(gratis, set())
        self.assertTrue(gratis < start < pro < premium)
        self.assertEqual(premium, set(R.TODOS))
        self.assertNotIn('dominio_proprio', pro)
        self.assertNotIn('publicidade_propria', pro)

    def test_portal_sem_plano_e_legado_com_tudo(self):
        legado = self.novo_portal('legado')
        self.assertTrue(R.portal_e_legado(legado))
        self.assertEqual(R.recursos_do_portal(legado), set(R.TODOS))

    def test_extra_concedido_pelo_master_soma_ao_plano(self):
        portal = self.novo_portal('extra', 'gratuito', recursos_extras=['seo_avancado', 'inexistente'])
        self.assertEqual(R.recursos_do_portal(portal), {'seo_avancado'})

    def test_codigo_desconhecido_falha_alto(self):
        with self.assertRaises(KeyError):
            R.tem_recurso(self.novo_portal('x', 'premium'), 'nao_existe')

    def test_plano_minimo_para_upgrade(self):
        self.assertEqual(R.plano_minimo_com('seo_avancado').codigo, 'profissional')
        self.assertEqual(R.plano_minimo_com('dominio_proprio').codigo, 'premium')
        self.assertEqual(R.plano_minimo_com('remover_marca').codigo, 'basico')


@override_settings(**CONFIG)
class PainelPorPlanoTests(BaseRecursos):
    TELAS = {
        'app_seo': 'seo_avancado',
        'app_envios': 'envios_leitores',
        'app_publicidade': 'publicidade_propria',
        'app_anuncio_novo': 'publicidade_propria',
        'app_audiencia': 'estatisticas',
    }

    def _status(self, codigo_plano):
        portal = self.novo_portal(f'p-{codigo_plano or "legado"}', codigo_plano)
        self.client.force_login(self.dono(portal))
        return {nome: self.client.get(reverse(nome), **self.host(portal)).status_code for nome in self.TELAS}

    def test_gratuito_bloqueia_todas_as_telas_pagas(self):
        self.assertEqual(set(self._status('gratuito').values()), {403})

    def test_tela_bloqueada_vende_o_upgrade(self):
        portal = self.novo_portal('vende', 'gratuito')
        self.client.force_login(self.dono(portal))
        resp = self.client.get(reverse('app_seo'), **self.host(portal))
        self.assertEqual(resp.status_code, 403)
        self.assertContains(resp, 'SEO avançado', status_code=403)
        self.assertContains(resp, 'Pro', status_code=403)
        self.assertContains(resp, reverse('app_assinatura'), status_code=403)

    def test_cada_plano_libera_so_o_seu(self):
        start = self._status('basico')
        self.assertEqual(start['app_audiencia'], 200)
        self.assertEqual(start['app_seo'], 403)
        self.client.logout()
        pro = self._status('profissional')
        self.assertEqual(pro['app_seo'], 200)
        self.assertEqual(pro['app_envios'], 200)
        self.assertEqual(pro['app_publicidade'], 403)
        self.client.logout()
        premium = self._status('premium')
        self.assertEqual(set(premium.values()), {200})

    def test_legado_continua_com_tudo(self):
        self.assertEqual(set(self._status(None).values()), {200})

    def test_extra_libera_tela_no_plano_inferior(self):
        portal = self.novo_portal('com-extra', 'gratuito', recursos_extras=['seo_avancado'])
        self.client.force_login(self.dono(portal))
        self.assertEqual(self.client.get(reverse('app_seo'), **self.host(portal)).status_code, 200)
        self.assertEqual(self.client.get(reverse('app_envios'), **self.host(portal)).status_code, 403)

    def test_post_tambem_e_bloqueado(self):
        portal = self.novo_portal('post', 'gratuito')
        self.client.force_login(self.dono(portal))
        resp = self.client.post(reverse('app_seo'), {'seo_title': 'Invadido'}, **self.host(portal))
        self.assertEqual(resp.status_code, 403)
        portal.refresh_from_db()
        self.assertNotEqual(portal.seo_title, 'Invadido')

    def test_master_da_plataforma_passa_para_suporte(self):
        portal = self.novo_portal('suporte', 'gratuito')
        master = User.objects.create_superuser('master-rec', 'm@x.test', 'senha-forte-123')
        self.client.force_login(master)
        self.assertEqual(self.client.get(reverse('app_seo'), **self.host(portal)).status_code, 200)

    def test_sidebar_mostra_cadeado_no_que_falta(self):
        portal = self.novo_portal('cadeado', 'basico')
        self.client.force_login(self.dono(portal))
        html = self.client.get(reverse('app_home'), **self.host(portal)).content.decode()
        self.assertEqual(html.count('app-nav__lock'), 3)  # envios, anúncios, SEO


@override_settings(**CONFIG)
class LimitesTests(BaseRecursos):
    def test_equipe_sem_editorial_so_admin(self):
        portal = self.novo_portal('eq-start', 'basico')
        self.client.force_login(self.dono(portal))
        resp = self.client.post(reverse('app_usuario_novo'), {
            'username': 'editor-x', 'password': 'Senha-forte-9876', 'papel': Membership.PAPEL_EDITOR,
        }, **self.host(portal))
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(User.objects.filter(username='editor-x').exists())
        form = self.client.get(reverse('app_usuario_novo'), **self.host(portal)).context['form']
        self.assertEqual([v for v, _ in form.fields['papel'].choices], [Membership.PAPEL_ADMIN])

    def test_equipe_editorial_no_pro(self):
        portal = self.novo_portal('eq-pro', 'profissional')
        self.client.force_login(self.dono(portal))
        resp = self.client.post(reverse('app_usuario_novo'), {
            'username': 'editor-y', 'password': 'Senha-forte-9876', 'papel': Membership.PAPEL_EDITOR,
        }, **self.host(portal))
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(Membership.objects.filter(portal=portal, usuario__username='editor-y', papel='editor').exists())

    def test_limite_de_pessoas_na_equipe(self):
        portal = self.novo_portal('eq-cheia', 'gratuito')
        dono = self.dono(portal)
        limite = portal.plano.max_usuarios
        for i in range(limite - 1):
            Membership.objects.create(usuario=User.objects.create_user(f'm{i}-cheia'), portal=portal)
        self.client.force_login(dono)
        resp = self.client.post(reverse('app_usuario_novo'), {
            'username': 'sobra', 'password': 'Senha-forte-9876', 'papel': Membership.PAPEL_ADMIN,
        }, **self.host(portal))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, f'até {limite} pessoas')
        self.assertFalse(User.objects.filter(username='sobra').exists())

    def test_limite_de_noticias_por_mes(self):
        plano = Plano.objects.create(codigo='teste-limite', nome='Teste', preco_mensal=10, max_noticias_mes=1)
        portal = self.novo_portal('noticias-limite')
        portal.plano = plano
        portal.save(update_fields=['plano'])
        self.client.force_login(self.dono(portal))
        cat = Categoria.all_objects.get(portal=portal)
        dados = {'titulo': 'Primeira', 'conteudo': 'Texto', 'categoria': cat.pk, 'autor': 'Redação'}
        self.client.post(reverse('app_noticia_nova'), dados, **self.host(portal))
        dados['titulo'] = 'Segunda'
        resp = self.client.post(reverse('app_noticia_nova'), dados, **self.host(portal))
        self.assertEqual(Noticia.all_objects.filter(portal=portal).count(), 1)
        self.assertContains(resp, '1 notícias por mês')

    def test_exclusivo_some_do_form_fora_do_premium(self):
        pro = self.novo_portal('ex-pro', 'profissional')
        self.client.force_login(self.dono(pro))
        form = self.client.get(reverse('app_noticia_nova'), **self.host(pro)).context['form']
        self.assertNotIn('exclusivo_assinantes', form.fields)
        self.client.logout()
        premium = self.novo_portal('ex-premium', 'premium')
        self.client.force_login(self.dono(premium))
        form = self.client.get(reverse('app_noticia_nova'), **self.host(premium)).context['form']
        self.assertIn('exclusivo_assinantes', form.fields)

    def test_limite_de_armazenamento(self):
        portal = self.novo_portal('disco', 'gratuito')
        arquivo = SimpleNamespace(size=2 * 1024 * 1024)
        limite = portal.plano.max_storage_mb * 1024 * 1024
        with mock.patch('plataforma.metrics.storage_bytes_portal', return_value=limite - 1024 * 1024):
            with self.assertRaises(R.LimiteExcedido):
                R.verificar_limite_armazenamento(portal, [arquivo])
            R.verificar_limite_armazenamento(portal, [SimpleNamespace(size=1024)])
        R.verificar_limite_armazenamento(portal, [])  # sem upload não calcula nada


@override_settings(**CONFIG)
class SitePublicoPorPlanoTests(BaseRecursos):
    def test_selo_portalup_so_no_gratuito(self):
        gratis = self.novo_portal('selo-gratis', 'gratuito')
        start = self.novo_portal('selo-start', 'basico')
        self.assertContains(self.client.get('/', **self.host(gratis)), 'Feito com <strong>PortalUP</strong>')
        self.assertNotContains(self.client.get('/', **self.host(start)), 'Feito com <strong>PortalUP</strong>')

    def test_envio_de_leitores_publico(self):
        gratis = self.novo_portal('env-gratis', 'gratuito')
        pro = self.novo_portal('env-pro', 'profissional')
        self.assertEqual(self.client.get(reverse('contribuir'), **self.host(gratis)).status_code, 404)
        self.assertEqual(self.client.get(reverse('contribuir'), **self.host(pro)).status_code, 200)
        self.assertNotContains(self.client.get('/', **self.host(gratis)), reverse('contribuir'))

    def test_adsense_proprio_so_com_publicidade_propria(self):
        pro = self.novo_portal('ads-pro', 'profissional', adsense_client_id='ca-pub-111')
        premium = self.novo_portal('ads-premium', 'premium', adsense_client_id='ca-pub-222')
        self.assertNotContains(self.client.get('/', **self.host(pro)), 'ca-pub-111')
        self.assertContains(self.client.get('/', **self.host(premium)), 'ca-pub-222')

    def test_dominio_proprio_exige_recurso(self):
        premium = self.novo_portal('dom-premium', 'premium', custom_domain='www.jornalpremium.com.br')
        start = self.novo_portal('dom-start', 'basico', custom_domain='www.jornalstart.com.br')
        self.assertEqual(self.client.get('/', HTTP_HOST='www.jornalpremium.com.br').status_code, 200)
        resp = self.client.get('/noticias/?p=2', HTTP_HOST='www.jornalstart.com.br')
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp['Location'], 'https://dom-start.test/noticias/?p=2')


@override_settings(**CONFIG)
class MasterRecursosTests(BaseRecursos):
    def setUp(self):
        self.master = User.objects.create_superuser('master-x', 'mx@x.test', 'senha-forte-123')
        self.client.force_login(self.master)

    def test_lista_de_planos_mostra_matriz_e_legado(self):
        self.novo_portal('sem-plano')
        resp = self.client.get(reverse('master_planos'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Recursos por plano')
        self.assertContains(resp, 'modo legado')

    def test_master_edita_recursos_do_plano(self):
        plano = Plano.objects.get(codigo='basico')
        dados = {
            'nome': plano.nome, 'descricao': plano.descricao, 'recursos': plano.recursos,
            'preco_mensal': plano.preco_mensal, 'ativo': 'on', 'ordem': plano.ordem,
            'max_storage_mb': plano.max_storage_mb, 'max_usuarios': plano.max_usuarios,
            'max_noticias_mes': '', 'recursos_habilitados': ['remover_marca', 'seo_avancado'],
            'kiwify_product_id': '', 'kiwify_plan_id': '', 'checkout_url': '',
        }
        resp = self.client.post(reverse('master_plano', args=[plano.pk]), dados)
        self.assertEqual(resp.status_code, 302)
        plano.refresh_from_db()
        self.assertEqual(plano.recursos_habilitados, ['remover_marca', 'seo_avancado'])

    def test_master_concede_extra_e_dominio_com_auditoria(self):
        portal = self.novo_portal('master-extra', 'gratuito')
        url = reverse('master_portal_acao', args=[portal.pk])
        self.client.post(url, {'acao': 'recursos', 'recursos_extras': ['dominio_proprio', 'xx']})
        self.client.post(url, {'acao': 'dominio', 'custom_domain': 'https://WWW.Cliente.com.br/'})
        portal.refresh_from_db()
        self.assertEqual(portal.recursos_extras, ['dominio_proprio'])
        self.assertEqual(portal.custom_domain, 'www.cliente.com.br')
        from plataforma.models import AuditLog
        self.assertTrue(AuditLog.objects.filter(acao='portal_recursos').exists())
        self.assertTrue(AuditLog.objects.filter(acao='portal_dominio').exists())

    def test_dominio_duplicado_recusado(self):
        self.novo_portal('dono-dominio', 'premium', custom_domain='www.unico.com.br')
        outro = self.novo_portal('quer-dominio', 'premium')
        self.client.post(reverse('master_portal_acao', args=[outro.pk]), {'acao': 'dominio', 'custom_domain': 'www.unico.com.br'})
        outro.refresh_from_db()
        self.assertEqual(outro.custom_domain, '')


@override_settings(**CONFIG)
class AudienciaIsoladaTests(BaseRecursos):
    def test_cliente_ve_so_o_proprio_portal(self):
        from django.utils import timezone
        from plataforma.models_leitura import LeituraDiaria

        meu = self.novo_portal('aud-meu', 'basico')
        vizinho = self.novo_portal('aud-vizinho', 'basico')
        hoje = timezone.localdate()
        LeituraDiaria.objects.create(portal=meu, dia=hoje, tipo='home', origem='direto', dispositivo='desktop', visualizacoes=7, visitas=3)
        LeituraDiaria.objects.create(portal=vizinho, dia=hoje, tipo='home', origem='direto', dispositivo='desktop', visualizacoes=900, visitas=500)
        self.client.force_login(self.dono(meu))
        resp = self.client.get(reverse('app_audiencia') + '?portal=' + str(vizinho.pk), **self.host(meu))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['visualizacoes'], 7)


@override_settings(**CONFIG)
class TemasTests(BaseRecursos):
    def _post_aparencia(self, portal, tema):
        dados = {
            'nome': portal.nome, 'cidade': 'Cacoal', 'estado': 'RO',
            'cor_primaria': '#0f766e', 'cor_secundaria': '#0f172a', 'cor_destaque': '#ea580c',
            'tema': tema,
        }
        return self.client.post(reverse('app_aparencia'), dados, **self.host(portal))

    def test_gratuito_nao_ativa_tema_premium_nem_forcando_post(self):
        portal = self.novo_portal('tema-gratis', 'gratuito')
        self.client.force_login(self.dono(portal))
        resp = self._post_aparencia(portal, 'editorial')
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'temas premium')
        portal.refresh_from_db()
        self.assertEqual(portal.tema, 'regional')  # segue o padrão; o premium foi recusado

    def test_pro_ativa_tema_premium_e_site_usa(self):
        portal = self.novo_portal('tema-pro', 'profissional')
        self.client.force_login(self.dono(portal))
        self.assertEqual(self._post_aparencia(portal, 'revista').status_code, 302)
        portal.refresh_from_db()
        self.assertEqual(portal.tema, 'revista')
        self.assertContains(self.client.get('/', **self.host(portal)), 'class="tema-revista')

    def test_downgrade_volta_ao_classico_sem_apagar_escolha(self):
        portal = self.novo_portal('tema-down', 'profissional', tema='agil')
        self.assertContains(self.client.get('/', **self.host(portal)), 'class="tema-agil')
        portal.plano = Plano.objects.get(codigo='basico')
        portal.save(update_fields=['plano'])
        self.assertContains(self.client.get('/', **self.host(portal)), 'class="tema-classico')
        portal.refresh_from_db()
        self.assertEqual(portal.tema, 'agil')

    def test_tema_invalido_vira_classico(self):
        from plataforma.temas import tema_efetivo
        portal = self.novo_portal('tema-x', 'premium', tema='nao-existe')
        self.assertEqual(tema_efetivo(portal), 'classico')

@override_settings(**CONFIG)
class SuportePrioritarioTests(BaseRecursos):
    def test_premium_aparece_primeiro_na_fila(self):
        from plataforma.models import ConversaAjuda

        gratis = self.novo_portal('fila-gratis', 'gratuito')
        premium = self.novo_portal('fila-premium', 'premium')
        dono_g, dono_p = self.dono(gratis), self.dono(premium)
        ConversaAjuda.all_objects.create(portal=premium, aberto_por=dono_p, assunto='Premium antigo')
        ConversaAjuda.all_objects.create(portal=gratis, aberto_por=dono_g, assunto='Gratis recente')
        master = User.objects.create_superuser('master-fila', 'f@x.test', 'senha-forte-123')
        self.client.force_login(master)
        resp = self.client.get(reverse('master_atendimento'))
        assuntos = [c.assunto for c in resp.context['conversas']]
        self.assertEqual(assuntos[0], 'Premium antigo')
        self.assertContains(resp, 'Prioritário')

@override_settings(**CONFIG)
class VendasTests(BaseRecursos):
    def test_comparacao_mostra_recursos_e_armazenamento_legivel(self):
        resp = self.client.get(reverse('pagina_vendas'), HTTP_HOST='localhost')
        self.assertContains(resp, '15 GB')
        self.assertNotContains(resp, '15360 MB')
        for recurso in R.CATALOGO:
            self.assertContains(resp, recurso.nome)

    def test_checkout_sem_link_nao_expoe_instrucao_interna(self):
        Plano.objects.filter(codigo='premium').update(checkout_url='')
        resp = self.client.get(reverse('pagina_checkout_plano', args=['premium']), HTTP_HOST='localhost')
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, 'checkout_url')
        self.assertContains(resp, 'falar com a equipe')
        master = User.objects.create_superuser('master-ck', 'ck@x.test', 'senha-forte-123')
        self.client.force_login(master)
        resp = self.client.get(reverse('pagina_checkout_plano', args=['premium']), HTTP_HOST='localhost')
        self.assertContains(resp, 'checkout_url')


@override_settings(**CONFIG)
class TemaRegionalTests(BaseRecursos):
    def test_regional_liberado_no_gratuito_e_padrao_de_portal_novo(self):
        from plataforma.temas import pode_usar_tema, tema_efetivo
        portal = self.novo_portal('reg-gratis', 'gratuito')
        self.assertEqual(portal.tema, 'regional')
        self.assertTrue(pode_usar_tema(portal, 'regional'))
        self.assertEqual(tema_efetivo(portal), 'regional')
        html = self.client.get('/', **self.host(portal)).content.decode()
        self.assertIn('class="tema-regional', html)

    def test_aviso_de_premium_aparece_para_quem_nao_tem(self):
        portal = self.novo_portal('reg-aviso', 'gratuito')
        self.client.force_login(self.dono(portal))
        resp = self.client.get(reverse('app_aparencia'), **self.host(portal))
        self.assertContains(resp, 'Temas premium')
        self.assertContains(resp, 'tema-thumb--regional')