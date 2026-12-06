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
