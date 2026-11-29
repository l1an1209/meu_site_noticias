"""Kiwify x planos: troca de plano na renovação e compra sem plano identificado."""
from django.test import TestCase, override_settings
from django.urls import reverse

from plataforma.models import Assinatura, AuditLog, Plano
from plataforma.services.onboarding import (
    master_alterar_plano,
    provisionar_pagamento_aprovado,
    resolver_plano_exato,
)
from plataforma.services.saude import portais_com_plano_nao_identificado, problemas_operacao


def _payload(sub='sub-k1', order='ord-k1', plan_id='', product_id='', email='cli@kiwify.test'):
    return {
        'order_id': order,
        'order_status': 'paid',
        'webhook_event_type': 'order_approved',
        'Product': {'product_id': product_id, 'product_name': 'PortalUP'},
        'Customer': {'full_name': 'Cliente K', 'email': email, 'city': 'Cacoal', 'state': 'RO'},
        'Subscription': {
            'id': sub, 'start_date': '2026-11-01T12:00:00Z', 'next_payment': '2026-12-01T12:00:00Z',
            'plan': {'id': plan_id, 'name': 'Plano'},
        },
    }


@override_settings(
    ALLOWED_HOSTS=['*'],
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    RESEND_API_KEY='',
    CACHES={'default': {'BACKEND': 'django.core.cache.backends.dummy.DummyCache'}},
)
class KiwifyPlanosTests(TestCase):
    def setUp(self):
        Plano.objects.filter(codigo='basico').update(kiwify_plan_id='kw-start')
        Plano.objects.filter(codigo='profissional').update(kiwify_plan_id='kw-pro')
        Plano.objects.filter(codigo='premium').update(kiwify_plan_id='kw-premium')

    def test_compra_com_plano_exato_nao_gera_alerta(self):
        res = provisionar_pagamento_aprovado(_payload(plan_id='kw-premium'))
        self.assertEqual(res['portal'].plano.codigo, 'premium')
        self.assertFalse(AuditLog.objects.filter(acao='plano_nao_identificado').exists())
        self.assertEqual(portais_com_plano_nao_identificado(), [])

    def test_compra_sem_plano_identificado_cria_portal_e_alerta_master(self):
        res = provisionar_pagamento_aprovado(_payload(plan_id='kw-desconhecido', product_id='prod-x'))
        portal = res['portal']
        self.assertIsNotNone(portal.plano)
        alerta = AuditLog.objects.get(acao='plano_nao_identificado')
        self.assertEqual(alerta.portal_id, portal.pk)
        self.assertEqual(alerta.detalhes['plan_id'], 'kw-desconhecido')
        self.assertEqual(portais_com_plano_nao_identificado(), [portal.pk])
        textos = [p['texto'] for p in problemas_operacao()]
        self.assertTrue(any('sem plano identificado' in t for t in textos))

        master_alterar_plano(portal, Plano.objects.get(codigo='premium'))
        self.assertEqual(portais_com_plano_nao_identificado(), [])

    def test_renovacao_com_outro_plano_atualiza_portal(self):
        res = provisionar_pagamento_aprovado(_payload(plan_id='kw-start'))
        portal = res['portal']
        self.assertEqual(portal.plano.codigo, 'basico')
        provisionar_pagamento_aprovado(_payload(order='ord-k2', plan_id='kw-pro'))
        portal.refresh_from_db()
        assinatura = Assinatura.objects.get(kiwify_subscription_id='sub-k1')
        self.assertEqual(portal.plano.codigo, 'profissional')
        self.assertEqual(assinatura.plano.codigo, 'profissional')
        log = AuditLog.objects.get(acao='plano_alterado_kiwify')
        self.assertEqual(log.detalhes, {'de': 'basico', 'para': 'profissional'})

    def test_renovacao_sem_id_reconhecido_nunca_rebaixa(self):
        res = provisionar_pagamento_aprovado(_payload(plan_id='kw-premium'))
        provisionar_pagamento_aprovado(_payload(order='ord-k3', plan_id='', product_id='prod-outro'))
        res['portal'].refresh_from_db()
        self.assertEqual(res['portal'].plano.codigo, 'premium')
        self.assertFalse(AuditLog.objects.filter(acao='plano_alterado_kiwify').exists())

    def test_plano_exato_ignora_plano_inativo(self):
        Plano.objects.filter(codigo='premium').update(ativo=False)
        self.assertIsNone(resolver_plano_exato({'plan_id': 'kw-premium', 'product_id': ''}))

    def test_alerta_de_plano_pago_sem_checkout(self):
        Plano.objects.filter(codigo='premium').update(checkout_url='')
        textos = [p['texto'] for p in problemas_operacao()]
        self.assertTrue(any('sem link de checkout' in t and 'Premium' in t for t in textos))
        Plano.objects.filter(ativo=True, preco_mensal__gt=0).update(checkout_url='https://pay.kiwify.com.br/x')
        textos = [p['texto'] for p in problemas_operacao()]
        self.assertFalse(any('sem link de checkout' in t for t in textos))
