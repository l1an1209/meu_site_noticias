"""AdSense na rede: verificação do site, ads.txt e anúncios nos portais da Rede Estadual."""
from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase, override_settings

from plataforma.models import ConfiguracaoMonetizacao, Plano, Portal
from plataforma.rede_estadual import MARCA
from plataforma.services.publicidade import limpar_cache_monetizacao, portal_deve_exibir_publicidade

PUB = 'ca-pub-5451545777538942'


@override_settings(ALLOWED_HOSTS=['*'], TENANT_COMPAT_FALLBACK=False, TENANT_BASE_DOMAIN='portalnoticias.com.br')
class AdsenseRedeTests(TestCase):
    def setUp(self):
        cache.clear()
        self.premium = Plano.objects.create(codigo='premium-t', nome='Premium', preco_mensal=Decimal('99'))
        self.rede = Portal.objects.create(
            nome='Portal Acre', slug='portal-acre', cidade='Rio Branco', estado='AC', plano=self.premium,
            status=Portal.STATUS_ATIVO, setup_concluido=True, cliente_nome=MARCA,
        )
        self.cliente = Portal.objects.create(
            nome='Jornal Pago', slug='jornal-pago', cidade='Vilhena', estado='RO', plano=self.premium,
            status=Portal.STATUS_ATIVO, setup_concluido=True, cliente_nome='Cliente',
        )

    def configurar(self, ativa):
        cfg = ConfiguracaoMonetizacao.obter()
        cfg.publisher_id = PUB
        cfg.ativa = ativa
        cfg.publicidade_pago = False
        cfg.save()
        limpar_cache_monetizacao()

    def test_meta_de_verificacao_aparece_mesmo_com_anuncios_desligados(self):
        self.configurar(ativa=False)
        raiz = self.client.get('/', HTTP_HOST='portalnoticias.com.br')
        self.assertContains(raiz, f'<meta name="google-adsense-account" content="{PUB}">')
        portal = self.client.get('/', HTTP_HOST='portal-acre.portalnoticias.com.br')
        self.assertContains(portal, f'<meta name="google-adsense-account" content="{PUB}">')
        self.assertNotContains(portal, 'adsbygoogle.js')  # anúncio só quando ativado

    def test_sem_publisher_nao_ha_meta(self):
        resp = self.client.get('/', HTTP_HOST='portalnoticias.com.br')
        self.assertNotContains(resp, 'google-adsense-account')

    def test_rede_estadual_exibe_anuncios_e_cliente_pago_nao(self):
        self.configurar(ativa=True)
        self.assertTrue(portal_deve_exibir_publicidade(self.rede))
        self.assertFalse(portal_deve_exibir_publicidade(self.cliente))
        pagina = self.client.get('/', HTTP_HOST='portal-acre.portalnoticias.com.br')
        self.assertContains(pagina, 'adsbygoogle.js?client=' + PUB)
        cliente = self.client.get('/', HTTP_HOST='jornal-pago.portalnoticias.com.br')
        self.assertNotContains(cliente, 'adsbygoogle.js?client=' + PUB)

    def test_ads_txt_na_raiz_e_no_portal_da_rede(self):
        self.configurar(ativa=True)
        linha = 'google.com, pub-5451545777538942, DIRECT, f08c47fec0942fa0'
        self.assertContains(self.client.get('/ads.txt', HTTP_HOST='portalnoticias.com.br'), linha)
        self.assertContains(self.client.get('/ads.txt', HTTP_HOST='portal-acre.portalnoticias.com.br'), linha)
        self.assertEqual(self.client.get('/ads.txt', HTTP_HOST='jornal-pago.portalnoticias.com.br').status_code, 404)

    def test_portal_da_rede_pode_ser_desligado_individualmente(self):
        self.configurar(ativa=True)
        self.rede.publicidade_modo = Portal.PUBLICIDADE_INATIVA
        self.rede.save()
        self.assertFalse(portal_deve_exibir_publicidade(self.rede))
