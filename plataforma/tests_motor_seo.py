"""Motor nacional de SEO, distribuição geográfica e PortalUP Intelligence."""
import json
import re
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from noticias.models import Categoria, Noticia
from plataforma.models import Portal
from plataforma.models_rede import DistribuicaoNoticia, NoticiaCentral
from plataforma.models_seo import BuscaDiaria, SincronizacaoGoogle
from plataforma.rede_estadual import MARCA
from plataforma.seo import auditoria, geo, meta
from plataforma.services import rede

User = get_user_model()
TEXTO = ' '.join(['Texto apurado pela redação com dados oficiais e entrevistas.'] * 30)


def _json_lds(html):
    return [json.loads(b) for b in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)]


@override_settings(ALLOWED_HOSTS=['*'], TENANT_COMPAT_FALLBACK=False, TENANT_BASE_DOMAIN='portalnoticias.com.br')
class BaseMotor(TestCase):
    def portal(self, slug, cidade, uf, rede_estadual=True):
        return Portal.objects.create(
            nome=f'Portal {cidade}', slug=slug, cidade=cidade, estado=uf,
            status=Portal.STATUS_ATIVO, setup_concluido=True,
            cliente_nome=MARCA if rede_estadual else 'Cliente Pago',
        )

    def noticia(self, portal, titulo, **kw):
        dados = {'portal': portal, 'titulo': titulo, 'conteudo': TEXTO, 'resumo': 'Resumo da matéria.'}
        dados.update(kw)
        return Noticia.all_objects.create(**dados)


class PaginaNoticiaSeoTests(BaseMotor):
    def setUp(self):
        self.ro = self.portal('portal-rondonia', 'Porto Velho', 'RO')
        self.cat = Categoria.all_objects.create(portal=self.ro, nome='Cidades')
        self.n = self.noticia(self.ro, 'Ponte do Madeira é liberada em Porto Velho', categoria=self.cat,
                              fonte_nome='Prefeitura', fonte_url='https://example.org/nota')
        self.host = {'HTTP_HOST': 'portal-rondonia.portalnoticias.com.br'}

    def test_url_antiga_redireciona_301_para_url_amigavel(self):
        resp = self.client.get(f'/noticia/{self.n.pk}/', **self.host)
        self.assertEqual(resp.status_code, 301)
        self.assertEqual(resp['Location'], f'/noticia/{self.n.pk}/ponte-do-madeira-e-liberada-em-porto-velho/')
        errado = self.client.get(f'/noticia/{self.n.pk}/slug-velho/', **self.host)
        self.assertEqual(errado.status_code, 301)

    def test_metadados_completos_e_absolutos(self):
        url = self.n.get_absolute_url()
        with mock.patch('plataforma.seo.meta.imagem_noticia', return_value='https://res.cloudinary.com/x/capa.jpg'):
            html = self.client.get(url, **self.host).content.decode()
        canonical = 'https://portal-rondonia.portalnoticias.com.br' + url
        self.assertIn(f'<link rel="canonical" href="{canonical}">', html)
        self.assertIn('max-image-preview:large', html)
        # Uma única og:image, absoluta e sem o host grudado na URL do Cloudinary.
        self.assertEqual(html.count('property="og:image"'), 1)
        self.assertIn('content="https://res.cloudinary.com/x/capa.jpg"', html)
        self.assertNotIn('portalnoticias.com.brhttps://', html)
        blocos = _json_lds(html)
        artigo = next(b for b in blocos if b.get('@type') == 'NewsArticle')
        self.assertEqual(artigo['mainEntityOfPage']['@id'], canonical)
        self.assertEqual(artigo['image'], ['https://res.cloudinary.com/x/capa.jpg'])
        self.assertEqual(artigo['isBasedOn'], 'https://example.org/nota')
        self.assertEqual(artigo['articleSection'], 'Cidades')
        self.assertTrue(any(b.get('@type') == 'BreadcrumbList' for b in blocos))
        self.assertIn('<title>Ponte do Madeira é liberada em Porto Velho | Portal Porto Velho</title>', html)

    def test_json_ld_nao_quebra_com_html_no_titulo(self):
        n = self.noticia(self.ro, 'Teste </script><script>alert(1)</script> título')
        html = self.client.get(n.get_absolute_url(), **self.host).content.decode()
        self.assertNotIn('</script><script>alert(1)', html)
        self.assertTrue(any(b.get('@type') == 'NewsArticle' for b in _json_lds(html)))

    def test_relacionadas_usam_url_amigavel(self):
        outra = self.noticia(self.ro, 'Feira de Porto Velho reúne produtores', categoria=self.cat)
        html = self.client.get(self.n.get_absolute_url(), **self.host).content.decode()
        self.assertIn(outra.get_absolute_url(), html)

    def test_slug_longo_corta_em_palavra_inteira(self):
        n = self.noticia(self.ro, 'Falta de atenção e desrespeito à sinalização elevam sinistros em Rondônia e motivam força-tarefa educativa')
        slug = meta.slug_noticia(n)
        self.assertLessEqual(len(slug), 80)
        self.assertTrue(slug.endswith('-e'), slug)
        self.assertEqual(meta.slug_noticia(self.noticia(self.ro, 'Curtir')), 'curtir-noticia')

    def test_curtir_nao_e_engolido_pela_rota_com_slug(self):
        resp = self.client.post(f'/noticia/{self.n.pk}/curtir/', **self.host)
        self.assertIn(resp.status_code, (302, 403))  # login exigido, não 405/404 da página


class SitemapsTests(BaseMotor):
    def setUp(self):
        self.ro = self.portal('portal-rondonia', 'Porto Velho', 'RO')
        self.host = {'HTTP_HOST': 'portal-rondonia.portalnoticias.com.br'}

    def test_news_sitemap_48h_abertas_e_robots(self):
        nova = self.noticia(self.ro, 'Nova lei estadual em Rondônia entra em vigor')
        velha = self.noticia(self.ro, 'Notícia de semana passada em Rondônia')
        Noticia.all_objects.filter(pk=velha.pk).update(data_publicacao=timezone.now() - timedelta(days=5))
        fechada = self.noticia(self.ro, 'Exclusiva para assinantes de Rondônia', exclusivo_assinantes=True)
        xml = self.client.get('/news-sitemap.xml', **self.host).content.decode()
        self.assertIn('xmlns:news="http://www.google.com/schemas/sitemap-news/0.9"', xml)
        self.assertIn(nova.get_absolute_url(), xml)
        self.assertNotIn(velha.get_absolute_url(), xml)
        self.assertNotIn(fechada.get_absolute_url(), xml)
        self.assertIn('<news:language>pt</news:language>', xml)
        robots = self.client.get('/robots.txt', **self.host).content.decode()
        self.assertIn('/news-sitemap.xml', robots)
        sitemap = self.client.get('/sitemap.xml', **self.host).content.decode()
        self.assertIn(nova.get_absolute_url(), sitemap)

    def test_categoria_vazia_fora_do_sitemap(self):
        Categoria.all_objects.create(portal=self.ro, nome='Vazia')
        cheia = Categoria.all_objects.create(portal=self.ro, nome='Política')
        self.noticia(self.ro, 'Assembleia de Rondônia vota orçamento', categoria=cheia)
        xml = self.client.get('/sitemap.xml', **self.host).content.decode()
        self.assertIn('/categoria/politica/', xml)
        self.assertNotIn('/categoria/vazia/', xml)

    def test_plataforma_nao_tem_news_sitemap_de_portal(self):
        xml = self.client.get('/news-sitemap.xml', HTTP_HOST='localhost').content.decode()
        self.assertNotIn('<url>', xml)


class DuplicadoEntrePortaisTests(BaseMotor):
    def setUp(self):
        self.master = User.objects.create_superuser('m', 'm@example.invalid', 'x')
        self.ro = self.portal('portal-rondonia', 'Porto Velho', 'RO')
        self.ac = self.portal('portal-acre', 'Rio Branco', 'AC')

    def test_copia_secundaria_aponta_canonical_para_a_principal(self):
        central = NoticiaCentral.objects.create(
            titulo='Governo de Rondônia anuncia concurso', conteudo=TEXTO, categoria_nome='Economia',
            estado='RO', status=NoticiaCentral.STATUS_REVISAO, criado_por=self.master,
        )
        # Acre recebe primeiro, mas a principal é a do estado da notícia (RO).
        rede.distribuir_para_portal(central, self.ac)
        rede.distribuir_para_portal(central, self.ro)
        copia_ac = Noticia.all_objects.get(portal=self.ac, origem_central=central)
        copia_ro = Noticia.all_objects.get(portal=self.ro, origem_central=central)
        self.assertEqual(meta.copia_principal(copia_ac).pk, copia_ro.pk)
        html = self.client.get(copia_ac.get_absolute_url(), HTTP_HOST='portal-acre.portalnoticias.com.br').content.decode()
        self.assertIn(f'rel="canonical" href="https://portal-rondonia.portalnoticias.com.br{copia_ro.get_absolute_url()}"', html)
        sm_ac = self.client.get('/sitemap.xml', HTTP_HOST='portal-acre.portalnoticias.com.br').content.decode()
        sm_ro = self.client.get('/sitemap.xml', HTTP_HOST='portal-rondonia.portalnoticias.com.br').content.decode()
        self.assertNotIn(copia_ac.get_absolute_url(), sm_ac)
        self.assertIn(copia_ro.get_absolute_url(), sm_ro)

    def test_distribuicao_bloqueia_titulo_repetido_no_portal(self):
        self.noticia(self.ro, 'Governo de Rondônia anuncia concurso público')
        central = NoticiaCentral.objects.create(
            titulo='Governo de Rondônia anuncia concurso público!', conteudo=TEXTO, categoria_nome='Economia',
            estado='RO', status=NoticiaCentral.STATUS_REVISAO, criado_por=self.master,
        )
        dist = rede.distribuir_para_portal(central, self.ro)
        self.assertEqual(dist.status, DistribuicaoNoticia.STATUS_FALHOU)
        self.assertIn('duplicar', dist.erro)
        self.assertEqual(Noticia.all_objects.filter(portal=self.ro).count(), 1)


class ClassificadorGeoTests(TestCase):
    def test_estado_cidade_e_regiao(self):
        c = geo.classificar('Ji-Paraná recebe feira', 'A feira em Ji-Paraná (RO) reúne produtores de Cacoal.')
        self.assertEqual((c.abrangencia, c.uf, c.cidade, c.regiao), ('estadual', 'RO', 'Ji-Paraná', 'Norte'))
        self.assertTrue(c.confiavel)

    def test_capital_vence_homonimo(self):
        c = geo.classificar('Samu de Boa Vista faz simulação', 'Equipes do Samu em Boa Vista treinaram resgate.')
        self.assertEqual(c.uf, 'RR')

    def test_sp_e_ro_nao_se_misturam(self):
        sp = geo.classificar('Metrô de São Paulo amplia linha', 'A linha da capital paulista ganha estação em São Paulo.')
        ro = geo.classificar('Porto Velho amplia coleta', 'A prefeitura de Porto Velho, em Rondônia, ampliou a coleta.')
        self.assertEqual(sp.ufs_destino, ['SP'])
        self.assertEqual(ro.ufs_destino, ['RO'])

    def test_nacional(self):
        c = geo.classificar('Copom mantém a Selic', 'O Banco Central decidiu manter a taxa; IBGE divulga inflação no Brasil.')
        self.assertEqual(c.abrangencia, 'nacional')
        self.assertEqual(len(c.ufs_destino), 27)

    def test_sem_evidencia_fica_indefinida(self):
        c = geo.classificar('Feliz Natal a todos', 'A praça central terá festa de Natal.')
        self.assertFalse(c.confiavel)

    def test_para_minusculo_nao_vira_estado(self):
        c = geo.classificar('Dicas para viajar', 'Veja dicas para viajar com segurança para o litoral.')
        self.assertNotEqual(c.uf, 'PA')


class DistribuicaoAutomaticaTests(BaseMotor):
    def setUp(self):
        self.master = User.objects.create_superuser('m', 'm@example.invalid', 'x')
        self.ro = self.portal('portal-rondonia', 'Porto Velho', 'RO')
        self.sp = self.portal('portal-sao-paulo', 'São Paulo', 'SP')
        self.cliente_ro = self.portal('jornal-vilhena', 'Vilhena', 'RO', rede_estadual=False)

    def central(self, titulo, conteudo, **kw):
        return NoticiaCentral.objects.create(
            titulo=titulo, conteudo=conteudo, categoria_nome='Geral', criado_por=self.master,
            modo_destino=NoticiaCentral.MODO_AUTOMATICO, status=NoticiaCentral.STATUS_REVISAO, **kw,
        )

    def test_noticia_de_rondonia_vai_so_ao_portal_de_rondonia_da_rede(self):
        c = self.central('Porto Velho inaugura hospital', 'O hospital de Porto Velho, em Rondônia, abre na segunda.')
        destinos, aviso = rede.destinos_da_noticia(c)
        self.assertEqual(aviso, '')
        self.assertEqual(list(destinos), [self.ro])  # nem SP, nem portal de cliente
        c.refresh_from_db()
        self.assertEqual(c.geo_classificacao['uf'], 'RO')

    def test_nacional_vai_a_todos_os_portais_da_rede(self):
        c = self.central('Copom mantém Selic', 'Banco Central e IBGE: decisão vale para todo o país.')
        destinos, _ = rede.destinos_da_noticia(c)
        self.assertEqual(set(destinos), {self.ro, self.sp})

    def test_duvida_nao_publica_sozinho(self):
        c = self.central('Feira de artesanato', 'A feira reúne artesãos neste fim de semana.')
        destinos, aviso = rede.destinos_da_noticia(c)
        self.assertFalse(destinos.exists())
        self.assertIn('manualmente', aviso)

    def test_uf_do_editor_prevalece(self):
        c = self.central('Feira de artesanato', 'A feira reúne artesãos.', estado='SP')
        destinos, _ = rede.destinos_da_noticia(c)
        self.assertEqual(list(destinos), [self.sp])


class SubdominioSemPortalTests(BaseMotor):
    def test_subdominio_inexistente_redireciona_para_dominio_principal(self):
        resp = self.client.get('/', HTTP_HOST='portal-bahia.portalnoticias.com.br')
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp['Location'], 'https://portalnoticias.com.br/')

    def test_portal_existente_continua_abrindo(self):
        self.portal('portal-rondonia', 'Porto Velho', 'RO')
        resp = self.client.get('/', HTTP_HOST='portal-rondonia.portalnoticias.com.br')
        self.assertEqual(resp.status_code, 200)


class AuditoriaTests(BaseMotor):
    def test_aponta_sem_imagem_sem_fonte_e_fora_da_regiao(self):
        ro = self.portal('portal-rondonia', 'Porto Velho', 'RO')
        n = self.noticia(ro, 'Metrô de São Paulo amplia linha', conteudo='Em São Paulo, a linha do metrô paulista foi ampliada em São Paulo.')
        codigos = {p['codigo'] for p in auditoria.auditar_noticia(n)}
        self.assertTrue({'sem_imagem', 'sem_fonte', 'texto_curto', 'fora_da_regiao'} <= codigos)


@override_settings(GOOGLE_SERVICE_ACCOUNT_JSON='', GSC_PROPERTY='', GA4_PROPERTY_ID='', GA4_MEASUREMENT_ID='')
class InteligenciaPainelTests(BaseMotor):
    def setUp(self):
        self.master = User.objects.create_superuser('m', 'm@example.invalid', 'x')
        self.ro = self.portal('portal-rondonia', 'Porto Velho', 'RO')
        self.noticia(self.ro, 'Porto Velho amplia coleta seletiva em Rondônia')

    def test_painel_mostra_27_estados_e_nao_inventa_dados_do_google(self):
        self.client.force_login(self.master)
        resp = self.client.get(reverse('master_inteligencia') + '?atualizar=1')
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'PortalUP Intelligence')
        self.assertEqual(len(resp.context['estados']), 27)
        self.assertIsNone(resp.context['totais']['impressoes'])
        self.assertContains(resp, 'sem dados')
        self.assertContains(resp, 'Falta GOOGLE_SERVICE_ACCOUNT_JSON')

    def test_sincronizar_sem_credencial_nao_registra_nada(self):
        self.client.force_login(self.master)
        self.client.post(reverse('master_inteligencia'))
        self.assertFalse(SincronizacaoGoogle.objects.exists())

    @override_settings(GOOGLE_SERVICE_ACCOUNT_JSON='{"type": "service_account", "private_key": "x", "client_email": "a@b"}',
                       GSC_PROPERTY='sc-domain:portalnoticias.com.br')
    def test_sincronizar_roda_em_segundo_plano_e_responde_na_hora(self):
        from plataforma import views_inteligencia as vi
        self.client.force_login(self.master)
        with mock.patch.object(vi.threading, 'Thread') as thread:
            resp = self.client.post(reverse('master_inteligencia'))
        self.assertEqual(resp.status_code, 302)
        thread.assert_called_once()
        thread.return_value.start.assert_called_once()
        vi._trava.release()  # a thread falsa não libera a trava

    @override_settings(GOOGLE_SERVICE_ACCOUNT_JSON='{"type": "service_account", "private_key": "x", "client_email": "a@b"}',
                       GSC_PROPERTY='sc-domain:portalnoticias.com.br')
    def test_painel_dispara_rotina_quando_ultima_e_antiga_e_nao_duplica(self):
        from plataforma import views_inteligencia as vi
        self.client.force_login(self.master)
        with mock.patch.object(vi.threading, 'Thread') as thread:
            self.client.get(reverse('master_inteligencia') + '?atualizar=1')
            self.client.get(reverse('master_inteligencia') + '?atualizar=1')  # trava: não inicia de novo
        self.assertEqual(thread.call_count, 1)
        vi._trava.release()
        SincronizacaoGoogle.objects.create(fonte=SincronizacaoGoogle.FONTE_GSC, ok=True, concluido_em=timezone.now())
        with mock.patch.object(vi.threading, 'Thread') as thread:
            self.client.get(reverse('master_inteligencia') + '?atualizar=1')
        thread.assert_not_called()  # última sincronização é recente

    def test_usuario_comum_nao_acessa(self):
        comum = User.objects.create_user('c', password='x')
        self.client.force_login(comum)
        self.assertEqual(self.client.get(reverse('master_inteligencia')).status_code, 403)

    def test_ga4_tag_so_com_id_configurado(self):
        host = {'HTTP_HOST': 'portal-rondonia.portalnoticias.com.br'}
        self.assertNotContains(self.client.get('/', **host), 'googletagmanager.com/gtag')
        with self.settings(GA4_MEASUREMENT_ID='G-TESTE123'):
            self.assertContains(self.client.get('/', **host), 'gtag/js?id=G-TESTE123')


class SearchConsoleParserTests(BaseMotor):
    """Testa só o tratamento da resposta da API (a chamada HTTP é substituída)."""

    @override_settings(GSC_PROPERTY='sc-domain:portalnoticias.com.br')
    def test_grava_por_portal_e_noticia(self):
        ro = self.portal('portal-rondonia', 'Porto Velho', 'RO')
        n = self.noticia(ro, 'Porto Velho amplia coleta seletiva')
        url = 'https://portal-rondonia.portalnoticias.com.br' + n.get_absolute_url()
        respostas = [
            {'rows': [{'keys': ['2026-11-20', url], 'clicks': 3, 'impressions': 40, 'position': 7.5},
                      {'keys': ['2026-11-20', 'https://outro.site/x'], 'clicks': 9, 'impressions': 9, 'position': 1}]},
            {'rows': [{'keys': ['2026-11-20', url, 'coleta seletiva porto velho'], 'clicks': 3, 'impressions': 40, 'position': 7.5}]},
        ]
        with mock.patch('plataforma.seo.google._post', side_effect=respostas):
            reg = __import__('plataforma.seo.google', fromlist=['x']).sincronizar_search_console(dias=1, sessao=object())
        self.assertTrue(reg.ok, reg.mensagem)
        pagina = BuscaDiaria.objects.get(tipo=BuscaDiaria.TIPO_PAGINA)
        self.assertEqual((pagina.portal, pagina.noticia, pagina.cliques, pagina.impressoes), (ro, n, 3, 40))
        consulta = BuscaDiaria.objects.get(tipo=BuscaDiaria.TIPO_CONSULTA)
        self.assertEqual(consulta.chave, 'coleta seletiva porto velho')
        self.assertEqual(BuscaDiaria.objects.count(), 2)  # host de fora ignorado
