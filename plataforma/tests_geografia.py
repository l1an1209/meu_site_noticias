"""Inteligência Geográfica: lugar da matéria e da busca, cruzamento e painel do Master."""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from noticias.models import Categoria, Noticia
from plataforma.models import Portal
from plataforma.models_leitura import ComportamentoLeitura, LeituraDiaria
from plataforma.models_seo import BuscaDiaria
from plataforma.rede_estadual import MARCA
from plataforma.services.inteligencia_geografica import analisar_geografia, lugar_da_consulta

User = get_user_model()
CACHE = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'geografia'}}
RO_TEXTO = ('A Prefeitura de Ji-Paraná, em Rondônia, anunciou obras no centro da cidade. '
            'O prefeito de Ji-Paraná disse que o governo de Rondônia ajudará. ') * 4
BA_TEXTO = ('A Prefeitura de Salvador, na Bahia, abriu vagas de emprego. O governo da Bahia apoia. ') * 4


@override_settings(ALLOWED_HOSTS=['*'], TENANT_COMPAT_FALLBACK=False, CACHES=CACHE)
class GeografiaTests(TestCase):
    def setUp(self):
        cache.clear()
        self.master = User.objects.create_superuser(username='m.geo', email='m.geo@example.invalid', password='chave-teste')
        self.comum = User.objects.create_user(username='c.geo', password='chave-teste')
        self.ro = Portal.objects.create(nome='Portal Rondônia', slug='geo-ro', cidade='Porto Velho', estado='RO',
                                        status=Portal.STATUS_ATIVO, setup_concluido=True, cliente_nome=MARCA)
        self.ba = Portal.objects.create(nome='Portal Bahia', slug='geo-ba', cidade='Salvador', estado='BA',
                                        status=Portal.STATUS_ATIVO, setup_concluido=True, cliente_nome=MARCA)
        self.cat = Categoria.all_objects.create(portal=self.ro, nome='Cidades')
        self.n_ro = Noticia.all_objects.create(portal=self.ro, titulo='Obras em Ji-Paraná', conteudo=RO_TEXTO, categoria=self.cat)
        self.n_ba = Noticia.all_objects.create(portal=self.ba, titulo='Vagas em Salvador', conteudo=BA_TEXTO)
        self.n_fora = Noticia.all_objects.create(portal=self.ba, titulo='Obras em Ji-Paraná também', conteudo=RO_TEXTO)
        hoje = timezone.localdate()
        self.hoje = hoje

        def ler(portal, noticia, v):
            LeituraDiaria.objects.create(portal=portal, noticia=noticia, dia=hoje, tipo='noticia', origem='direto',
                                         dispositivo='mobile', referencia=str(noticia.pk), visualizacoes=v, visitas=v)
        ler(self.ro, self.n_ro, 40)
        ler(self.ba, self.n_ba, 4)
        ler(self.ba, self.n_fora, 2)
        ComportamentoLeitura.objects.create(portal=self.ro, noticia=self.n_ro, dia=hoje, medidas=4, segundos=240, engajadas=3, ate_fim=2)
        for chave, imp in (('prefeitura de cacoal vagas', 12), ('tempo em natal', 9), ('ji-parana obras', 6)):
            BuscaDiaria.objects.create(portal=self.ro, dia=hoje, tipo='consulta', chave=chave, impressoes=imp, cliques=1)

    def test_lugar_da_consulta_nao_adivinha(self):
        self.assertEqual(lugar_da_consulta('prefeitura de cacoal vagas', 'RO')['cidade'], 'Cacoal')
        self.assertEqual(lugar_da_consulta('vagas em cacoal', 'RO')['uf'], 'RO')
        # Nome que também é palavra comum não vira município.
        natal = lugar_da_consulta('feliz natal', 'RO')
        self.assertEqual((natal['cidade'], natal['origem']), ('', 'portal'))
        self.assertEqual(lugar_da_consulta('eleicao em mato grosso do sul', 'RO')['uf'], 'MS')
        self.assertEqual(lugar_da_consulta('ir para casa', 'RO')['origem'], 'portal')

    def test_analise_cruza_oferta_interesse_e_busca(self):
        dados = analisar_geografia(dias=30, usar_cache=False)
        ufs = {l['uf']: l for l in dados['ufs']}
        self.assertEqual(ufs['RO']['materias'], 1 + 1)  # a matéria de Ji-Paraná publicada na Bahia pertence a RO
        self.assertEqual(ufs['RO']['leituras'], 42)
        self.assertEqual(ufs['BA']['materias'], 1)
        self.assertEqual(ufs['RO']['tempo_medio'], 60)
        self.assertEqual(ufs['RO']['pct_fim'], 50)
        self.assertEqual(ufs['RO']['busca'], 12 + 6 + 9)  # "tempo em natal" cai no estado do portal
        self.assertEqual(dados['qualidade']['n_fora'], 1)
        nomes = {(c['uf'], c['cidade']): c for c in dados['cidades']}
        self.assertEqual(nomes[('RO', 'Ji-Paraná')]['materias'], 2)
        self.assertEqual(nomes[('RO', 'Ji-Paraná')]['busca'], 6)
        sem_cobertura = [c['cidade'] for c in dados['cidades_sem_cobertura']]
        self.assertIn('Cacoal', sem_cobertura)
        self.assertTrue(dados['poucos_dados'] is False)
        self.assertTrue(any('Cacoal' in o['texto'] for o in dados['oportunidades']))

    def test_poucos_dados_nao_recomenda(self):
        LeituraDiaria.objects.all().delete()
        dados = analisar_geografia(dias=30, usar_cache=False)
        self.assertTrue(dados['poucos_dados'])
        self.assertEqual([o['tipo'] for o in dados['oportunidades']], ['base'])

    def test_sincroniza_local_dos_leitores_com_mock(self):
        from unittest import mock

        from plataforma.models_seo import VisitaGA4Local
        from plataforma.seo import google

        def dims(*v):
            return [{'value': x} for x in v]

        def met(*v):
            return [{'value': str(x)} for x in v]

        d = self.hoje.strftime('%Y%m%d')
        geral = {'rows': [{'dimensionValues': dims(d, 'geo-ro.test'), 'metricValues': met(5, 6, 9)}]}
        organico = {'rows': []}
        local = {'rows': [
            {'dimensionValues': dims(d, 'geo-ro.test', 'Brazil', 'BR-RO', 'Rondônia', 'Ji-Paraná'), 'metricValues': met(3, 3, 4)},
            {'dimensionValues': dims(d, 'geo-ro.test', 'Brazil', '', 'State of São Paulo', 'Campinas'), 'metricValues': met(1, 1, 1)},
            {'dimensionValues': dims(d, 'geo-ro.test', 'Brazil', 'BR-RO', 'Rondônia', '(not set)'), 'metricValues': met(1, 1, 2)},
            {'dimensionValues': dims(d, 'geo-ro.test', 'Portugal', 'PT-11', 'Lisbon', 'Lisbon'), 'metricValues': met(2, 2, 2)},
            {'dimensionValues': dims(d, 'outro-host.test', 'Brazil', 'BR-RO', 'Rondônia', 'Cacoal'), 'metricValues': met(9, 9, 9)},
        ]}
        with override_settings(GA4_PROPERTY_ID='123'), \
                mock.patch.object(google, '_mapa_hosts', return_value={'geo-ro.test': self.ro}), \
                mock.patch.object(google, '_post', side_effect=[geral, organico, local]):
            reg = google.sincronizar_ga4(dias=7, sessao=object())
        self.assertTrue(reg.ok)
        self.assertIn('Local dos leitores: 4 linhas', reg.mensagem)
        linhas = {(l.uf, l.cidade): l.usuarios for l in VisitaGA4Local.objects.all()}
        self.assertEqual(linhas, {('RO', 'Ji-Paraná'): 3, ('SP', 'Campinas'): 1, ('RO', ''): 1, ('', ''): 2})

    def test_local_falhando_nao_derruba_ga4(self):
        from unittest import mock

        from plataforma.seo import google

        geral = {'rows': []}
        with override_settings(GA4_PROPERTY_ID='123'), \
                mock.patch.object(google, '_mapa_hosts', return_value={}), \
                mock.patch.object(google, '_post', side_effect=[geral, geral, RuntimeError('dimensao invalida')]):
            reg = google.sincronizar_ga4(dias=7, sessao=object())
        self.assertTrue(reg.ok)
        self.assertIn('Local dos leitores falhou', reg.mensagem)

    def test_origem_dos_leitores_gera_oportunidades(self):
        from plataforma.models_seo import VisitaGA4Local

        hoje = self.hoje
        VisitaGA4Local.objects.create(portal=self.ba, dia=hoje, uf='SP', cidade='Campinas', usuarios=25)
        VisitaGA4Local.objects.create(portal=self.ba, dia=hoje, uf='BA', cidade='Salvador', usuarios=5)
        VisitaGA4Local.objects.create(portal=self.ro, dia=hoje, uf='RO', cidade='Cacoal', usuarios=4)
        dados = analisar_geografia(dias=30, usar_cache=False)
        self.assertTrue(dados['tem_origem'])
        ufs = {l['uf']: l for l in dados['ufs']}
        self.assertEqual(ufs['SP']['leitores'], 25)
        textos = ' '.join(o['texto'] for o in dados['oportunidades'])
        self.assertIn('Portal Bahia', textos)
        self.assertIn('fora de Bahia', textos)
        self.assertIn('4 leitores vindos de lá', textos)
        self.client.force_login(self.master)
        detalhe = self.client.get(reverse('master_geografia'), {'uf': 'BA'}, HTTP_HOST='localhost')
        self.assertContains(detalhe, 'De onde leem o portal de BA')

    def test_painel_master_e_permissoes(self):
        self.client.force_login(self.comum)
        self.assertEqual(self.client.get(reverse('master_geografia'), HTTP_HOST='localhost').status_code, 403)
        self.client.force_login(self.master)
        resp = self.client.get(reverse('master_geografia'), HTTP_HOST='localhost')
        self.assertContains(resp, 'Oportunidades geográficas')
        self.assertContains(resp, 'Mapa de blocos')
        detalhe = self.client.get(reverse('master_geografia'), {'uf': 'RO', 'metrica': 'leituras', 'dias': 7}, HTTP_HOST='localhost')
        self.assertContains(detalhe, 'Municípios de RO')
        self.assertContains(detalhe, 'Ji-Paraná')
        lixo = self.client.get(reverse('master_geografia'), {'uf': 'XX', 'metrica': 'x', 'dias': 'abc'}, HTTP_HOST='localhost')
        self.assertEqual(lixo.status_code, 200)
