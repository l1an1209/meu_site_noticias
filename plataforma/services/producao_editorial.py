"""Produção editorial do motor: recebe matérias redigidas, valida, guarda para revisão e publica com aprovação.

Reaproveita a Rede de Notícias: a matéria vira uma NoticiaCentral "em revisão" e só vai aos portais
depois que o Master aprova e manda publicar (mesma distribuição, mesma proteção contra duplicidade).
O motor nunca publica sozinho e nunca anexa imagem: só sugere, com origem e licença para conferir.
"""
import ipaddress
import logging
import re
import socket
from collections import defaultdict
from datetime import date, timedelta
from difflib import SequenceMatcher
from urllib.parse import urlparse

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from noticias.models import Noticia
from plataforma.models_motor import MateriaMotor
from plataforma.models_rede import NoticiaCentral
from plataforma.seo.geo import normalizar
from plataforma.services.geografia import UFS, normalizar_uf
from plataforma.services.rede import destinos_da_noticia, distribuir, noticia_parecida_no_portal

logger = logging.getLogger(__name__)

MIN_PALAVRAS = 150
LIMIAR_TITULO_ENTRE_MATERIAS = 0.85
LIMIAR_TEXTO_PARECIDO = 0.35   # proporção de trechos de 6 palavras iguais a outra matéria do portal
DIAS_FATO_ANTIGO = 10
LIMITE_LOTE_DIA = 120
AUTORIA = 'Redação PortalUP'


def _portal_da_uf(uf):
    from plataforma.services.motor_nacional import _portais_rede
    return _portais_rede().get(uf)


def _trechos(texto, n=6):
    palavras = normalizar(texto).split()
    return {' '.join(palavras[i:i + n]) for i in range(max(len(palavras) - n + 1, 0))}


def _texto_parecido(portal, conteudo, dias=30):
    """Maior proporção de trechos copiados de uma notícia recente do mesmo portal (0 a 1)."""
    alvo = _trechos(conteudo)
    if not alvo:
        return 0.0, None
    limite = timezone.now() - timedelta(days=dias)
    melhor, quem = 0.0, None
    for n in Noticia.all_objects.filter(portal=portal, data_publicacao__gte=limite).only('pk', 'titulo', 'conteudo').order_by('-data_publicacao')[:300]:
        outro = _trechos(n.conteudo or '')
        if not outro:
            continue
        prop = len(alvo & outro) / len(alvo)
        if prop > melhor:
            melhor, quem = prop, n
    return melhor, quem


def _url_publica(url):
    """True só para http(s) cujo host resolve para endereço público (evita acessar rede interna)."""
    try:
        p = urlparse(url)
        if p.scheme not in ('http', 'https') or not p.hostname:
            return False
        for info in socket.getaddrinfo(p.hostname, None):
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
                return False
        return True
    except Exception:
        return False


def _abrir_fonte(url):
    """Tenta abrir a fonte (GET leve). True = respondeu 2xx/3xx, False = erro, None = não testado."""
    if not getattr(settings, 'MOTOR_VERIFICAR_FONTES', True):
        return None
    if not _url_publica(url):
        return False
    import urllib.request
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'PortalUP-Verificador/1.0'})
        with urllib.request.urlopen(req, timeout=5) as resp:  # noqa: S310 - host público validado acima
            return 200 <= resp.status < 400
    except Exception:
        return False


def _lista(valor, limite=12):
    if not isinstance(valor, list):
        return []
    return [str(v).strip()[:300] for v in valor if str(v).strip()][:limite]


def _data(valor):
    if not valor:
        return None
    try:
        return date.fromisoformat(str(valor)[:10])
    except ValueError:
        return False


def validar(item):
    """Normaliza e valida. Devolve (dados, erros, alertas). Erros bloqueiam a entrada da matéria."""
    erros, alertas = [], []
    uf = normalizar_uf(str(item.get('uf', '')))
    if uf not in UFS:
        erros.append('UF inválida.')
    portal = _portal_da_uf(uf) if uf in UFS else None
    if uf in UFS and portal is None:
        erros.append(f'Não há portal da Rede Estadual ativo para {uf}.')

    titulo = str(item.get('titulo', '')).strip()
    subtitulo = str(item.get('subtitulo', '')).strip()
    conteudo = str(item.get('conteudo', '')).strip()
    categoria = str(item.get('categoria', '')).strip()
    if not 25 <= len(titulo) <= 200:
        erros.append('Título deve ter de 25 a 200 caracteres.')
    if not subtitulo or len(subtitulo) > 300:
        erros.append('Subtítulo obrigatório, até 300 caracteres.')
    if len(conteudo.split()) < MIN_PALAVRAS:
        erros.append(f'Texto curto: mínimo de {MIN_PALAVRAS} palavras.')
    if not categoria or len(categoria) > 100:
        erros.append('Categoria obrigatória.')

    fontes = []
    for f in (item.get('fontes') or [])[:8]:
        if not isinstance(f, dict):
            continue
        nome, url = str(f.get('nome', '')).strip()[:160], str(f.get('url', '')).strip()[:500]
        if nome and urlparse(url).scheme in ('http', 'https') and urlparse(url).hostname:
            fontes.append({'nome': nome, 'url': url, 'data': str(f.get('data', ''))[:10]})
    if not fontes:
        erros.append('Sem fonte verificável: informe ao menos uma fonte com nome e link http(s).')

    kw = _lista(item.get('palavras_chave'), 10)
    if len(kw) < 3:
        erros.append('Informe ao menos 3 palavras-chave.')
    titulo_seo = str(item.get('titulo_seo', '')).strip()
    meta = str(item.get('meta_descricao', '')).strip()
    if not titulo_seo or len(titulo_seo) > 70:
        erros.append('Título SEO obrigatório, até 70 caracteres.')
    if not meta or len(meta) > 160:
        erros.append('Meta descrição obrigatória, até 160 caracteres.')

    data_fato = _data(item.get('data_fato'))
    if data_fato is False:
        erros.append('data_fato inválida (use AAAA-MM-DD).')
        data_fato = None
    elif data_fato:
        if data_fato > timezone.localdate():
            erros.append('data_fato no futuro.')
        elif (timezone.localdate() - data_fato).days > DIAS_FATO_ANTIGO:
            alertas.append(f'Fato de {data_fato:%d/%m/%Y}: com mais de {DIAS_FATO_ANTIGO} dias, confira se ainda é atual.')
    else:
        alertas.append('Data do acontecimento não informada.')

    img = item.get('imagem_sugestao') or {}
    img = {k: str(img.get(k, ''))[:300] for k in ('descricao', 'origem_url', 'licenca')} if isinstance(img, dict) else {}
    if img.get('descricao') and not (img.get('origem_url') and img.get('licenca')):
        alertas.append('Imagem sugerida sem origem ou licença verificadas: não use sem conferir os direitos.')
    if not img.get('descricao'):
        alertas.append('Sem sugestão de imagem: a matéria ficará sem capa (fora do Google Discover).')

    dados = {
        'uf': uf, 'portal': portal, 'titulo': titulo, 'subtitulo': subtitulo, 'conteudo': conteudo, 'categoria': categoria,
        'cidade': str(item.get('cidade', '')).strip()[:80], 'local_fato': str(item.get('local_fato', '')).strip()[:160],
        'data_fato': data_fato, 'fontes': fontes, 'palavras_chave': kw, 'titulo_seo': titulo_seo, 'meta_descricao': meta,
        'imagem_sugestao': img, 'fatos_confirmados': _lista(item.get('fatos_confirmados')),
        'nao_confirmados': _lista(item.get('nao_confirmados')), 'motivo_pauta': str(item.get('motivo_pauta', '')).strip()[:300],
    }
    if not erros:
        _checar_duplicidade(dados, erros)
    return dados, erros, alertas


def _checar_duplicidade(dados, erros):
    portal = dados['portal']
    repetida = noticia_parecida_no_portal(portal, dados['titulo'])
    if repetida is not None:
        erros.append(f'Duplicada: o portal já tem "{repetida.titulo[:90]}" (id {repetida.pk}).')
        return
    alvo = normalizar(dados['titulo'])
    for outra in MateriaMotor.objects.filter(uf=dados['uf']).exclude(aprovacao=MateriaMotor.APROVACAO_REJEITADA).select_related('central'):
        if SequenceMatcher(None, alvo, normalizar(outra.central.titulo)).ratio() >= LIMIAR_TITULO_ENTRE_MATERIAS:
            erros.append(f'Duplicada: já existe na central "{outra.central.titulo[:90]}" (id {outra.central_id}).')
            return
    prop, quem = _texto_parecido(portal, dados['conteudo'])
    if prop >= LIMIAR_TEXTO_PARECIDO:
        erros.append(f'Texto semelhante demais a "{quem.titulo[:80]}" ({round(prop * 100)}% de trechos iguais): reescreva com apuração própria.')


def registrar_materia(item):
    """Valida e grava uma matéria em revisão. Devolve {'ok', 'id', 'erros', 'alertas'}."""
    dados, erros, alertas = validar(item)
    if erros:
        return {'ok': False, 'erros': erros, 'alertas': alertas}
    acessiveis = 0
    for f in dados['fontes'][:3]:
        r = _abrir_fonte(f['url'])
        f['acessivel'] = r
        acessiveis += 1 if r else 0
    if not acessiveis:
        alertas.append('O servidor não conseguiu abrir nenhuma fonte: confira o link à mão antes de aprovar.')
    cidade = dados['cidade']
    with transaction.atomic():
        central = NoticiaCentral.objects.create(
            titulo=dados['titulo'], resumo=dados['subtitulo'], conteudo=dados['conteudo'], categoria_nome=dados['categoria'],
            cidade=cidade, estado=dados['uf'], tags=', '.join(dados['palavras_chave'])[:200],
            fonte='; '.join(f['nome'] for f in dados['fontes'])[:160], autoria=AUTORIA,
            # Rede Estadual: um portal por UF. "Municipal" só alcançaria portal da mesma cidade; o município fica gravado.
            alcance=NoticiaCentral.ALCANCE_ESTADUAL,
            status=NoticiaCentral.STATUS_REVISAO, modo_destino=NoticiaCentral.MODO_ESTADO, filtro_estado=dados['uf'],
            filtro_cidade='',
        )
        materia = MateriaMotor.objects.create(
            central=central, uf=dados['uf'], cidade=cidade, subtitulo=dados['subtitulo'], local_fato=dados['local_fato'],
            data_fato=dados['data_fato'], fontes=dados['fontes'], titulo_seo=dados['titulo_seo'], meta_descricao=dados['meta_descricao'],
            imagem_sugestao=dados['imagem_sugestao'], fatos_confirmados=dados['fatos_confirmados'],
            nao_confirmados=dados['nao_confirmados'], motivo_pauta=dados['motivo_pauta'], alertas=alertas,
            fonte_conferida=bool(acessiveis), lote=timezone.localdate(),
        )
    return {'ok': True, 'id': central.pk, 'materia_id': materia.pk, 'erros': [], 'alertas': alertas}


def aprovar(materia, usuario, fonte_conferida=False):
    """Aprova. Sem fonte aberta pelo servidor, exige que o Master declare que conferiu a fonte."""
    if materia.aprovacao == MateriaMotor.APROVACAO_REJEITADA:
        return False, 'Matéria rejeitada: edite e reenvie para revisão antes de aprovar.'
    if not materia.fonte_conferida and not fonte_conferida:
        return False, 'Confirme que você conferiu a fonte (o servidor não conseguiu abri-la).'
    materia.fonte_conferida = True
    materia.aprovacao = MateriaMotor.APROVACAO_APROVADA
    materia.decidido_por, materia.decidido_em, materia.motivo_rejeicao = usuario, timezone.now(), ''
    materia.save()
    return True, 'Matéria aprovada. Agora pode publicar.'


def rejeitar(materia, usuario, motivo=''):
    materia.aprovacao = MateriaMotor.APROVACAO_REJEITADA
    materia.motivo_rejeicao = (motivo or 'Sem motivo informado.')[:300]
    materia.decidido_por, materia.decidido_em = usuario, timezone.now()
    materia.save()
    NoticiaCentral.objects.filter(pk=materia.central_id).update(status=NoticiaCentral.STATUS_ARQUIVADA)
    return True, 'Matéria rejeitada e arquivada. O motivo alimenta o aprendizado.'


def publicar(materia, usuario):
    """Publica só matéria aprovada, no portal do estado, pela distribuição normal da Rede."""
    central = materia.central
    if materia.aprovacao != MateriaMotor.APROVACAO_APROVADA:
        return False, 'Aprove a matéria antes de publicar.'
    if central.status == NoticiaCentral.STATUS_PUBLICADA:
        return False, 'Esta matéria já foi publicada.'
    destinos, aviso = destinos_da_noticia(central)
    if aviso or not destinos.exists():
        return False, aviso or 'Nenhum portal elegível para este estado.'
    resultados, _ = distribuir(central, destinos)
    ok = [r for r in resultados if r.status == r.STATUS_PUBLICADO]
    if not ok:
        erro = next((r.erro for r in resultados if r.erro), 'Nenhuma entrega concluída.')
        NoticiaCentral.objects.filter(pk=central.pk).update(ultimo_erro=erro[:500])
        return False, erro
    central.status = NoticiaCentral.STATUS_PUBLICADA
    central.publicado_em = timezone.now()
    central.revisado_por = usuario
    central.ultimo_erro = ''
    central.save(update_fields=['status', 'publicado_em', 'revisado_por', 'ultimo_erro', 'atualizado_em'])
    return True, f'Publicada em {len(ok)} portal.' if len(ok) == 1 else f'Publicada em {len(ok)} portais.'


def central_por_estado(filtro='pendentes'):
    """Matérias do motor agrupadas por estado, para a Central de Publicação."""
    qs = MateriaMotor.objects.select_related('central', 'decidido_por')
    if filtro == 'aprovadas':
        qs = qs.filter(aprovacao=MateriaMotor.APROVACAO_APROVADA).exclude(central__status=NoticiaCentral.STATUS_PUBLICADA)
    elif filtro == 'publicadas':
        qs = qs.filter(central__status=NoticiaCentral.STATUS_PUBLICADA)
    elif filtro == 'rejeitadas':
        qs = qs.filter(aprovacao=MateriaMotor.APROVACAO_REJEITADA)
    else:
        filtro = 'pendentes'
        qs = qs.filter(aprovacao=MateriaMotor.APROVACAO_PENDENTE)
    grupos = defaultdict(list)
    for m in qs.order_by('uf', '-criado_em'):
        grupos[m.uf].append(m)
    contagens = {
        'pendentes': MateriaMotor.objects.filter(aprovacao=MateriaMotor.APROVACAO_PENDENTE).count(),
        'aprovadas': MateriaMotor.objects.filter(aprovacao=MateriaMotor.APROVACAO_APROVADA).exclude(central__status=NoticiaCentral.STATUS_PUBLICADA).count(),
        'publicadas': MateriaMotor.objects.filter(central__status=NoticiaCentral.STATUS_PUBLICADA).count(),
        'rejeitadas': MateriaMotor.objects.filter(aprovacao=MateriaMotor.APROVACAO_REJEITADA).count(),
    }
    return filtro, sorted(grupos.items()), contagens


def briefing():
    """Pauta do dia por estado para o agente: o que falta, o que rende, o que já existe (evita duplicar)."""
    from django.db.models import Sum

    from plataforma.models_leitura import LeituraDiaria
    from plataforma.services.inteligencia_geografica import analisar_geografia
    from plataforma.services.motor_nacional import _portais_rede, aprendizado

    agora = timezone.now()
    hoje = timezone.localdate()
    por_uf = _portais_rede()
    ids = [p.pk for p in por_uf.values()]
    aprend = aprendizado()
    try:
        geo = analisar_geografia(dias=30)
    except Exception:
        geo = {'cidades_sem_cobertura': []}
    sem_cob = defaultdict(list)
    for c in geo.get('cidades_sem_cobertura', []):
        sem_cob[c['uf']].append({'cidade': c['cidade'], 'busca': c.get('busca'), 'leitores': c.get('leitores')})
    pautas = defaultdict(list)
    try:
        from plataforma.seo.inteligencia import painel
        for p in painel(dias=28).get('pautas', []):
            pautas[normalizar_uf(p['uf'])].append({'consulta': p['consulta'], 'impressoes': p['impressoes']})
    except Exception:
        pass
    sete, catorze = hoje - timedelta(days=6), hoje - timedelta(days=13)
    atual, anterior = {}, {}
    for destino, ini, fim in ((atual, sete, hoje), (anterior, catorze, sete - timedelta(days=1))):
        for r in LeituraDiaria.objects.filter(portal_id__in=ids, dia__gte=ini, dia__lte=fim).values('portal_id').annotate(v=Sum('visualizacoes')):
            destino[r['portal_id']] = r['v'] or 0
    ufs = []
    for uf, portal in sorted(por_uf.items()):
        recentes = list(Noticia.all_objects.filter(portal=portal, data_publicacao__gte=agora - timedelta(days=14)).order_by('-data_publicacao').values_list('titulo', 'data_publicacao')[:40])
        ult = recentes[0][1] if recentes else None
        pub_48 = sum(1 for _, d in recentes if d >= agora - timedelta(hours=48))
        em_central = list(MateriaMotor.objects.filter(uf=uf, aprovacao=MateriaMotor.APROVACAO_PENDENTE).values_list('central__titulo', flat=True)[:20])
        l = [atual.get(portal.pk, 0), anterior.get(portal.pk, 0)]
        desejadas = 2 if pub_48 == 0 else (1 if pub_48 < 3 else 0)
        ufs.append({
            'uf': uf, 'portal': portal.nome, 'estado': portal.estado, 'publicadas_48h': pub_48,
            'ultima_publicacao': ult.isoformat(timespec='minutes') if ult else None,
            'leituras_7d': l[0], 'leituras_7d_anteriores': l[1],
            'prioridade': (3 if pub_48 == 0 else 1) + (1 if l[1] and l[0] < 0.7 * l[1] else 0),
            'materias_desejadas': desejadas,
            'titulos_recentes': [t for t, _ in recentes], 'ja_na_central': em_central,
            'editorias_fortes': [c['editoria'] for c in aprend['reforcar'] if c['uf'] == uf],
            'editorias_fracas': [c['editoria'] for c in aprend['rever'] if c['uf'] == uf],
            'buscas_sem_materia': pautas.get(uf, [])[:6], 'cidades_sem_cobertura': sem_cob.get(uf, [])[:6],
            'rejeicoes_recentes': list(MateriaMotor.objects.filter(uf=uf, aprovacao=MateriaMotor.APROVACAO_REJEITADA).order_by('-decidido_em').values_list('motivo_rejeicao', flat=True)[:3]),
        })
    ufs.sort(key=lambda u: (-u['prioridade'], u['uf']))
    return {'data': hoje.isoformat(), 'regras': REGRAS_PARA_AGENTE, 'ufs': ufs}


REGRAS_PARA_AGENTE = [
    'Pesquise só fatos reais e recentes em fontes confiáveis e abertas; cite nome e link de cada fonte.',
    'Reescreva com apuração própria; nunca copie trechos de outros veículos.',
    'Não invente fatos, declarações, números ou fontes. Separe o confirmado do que ainda não foi confirmado.',
    'Não repita títulos de titulos_recentes nem de ja_na_central.',
    'Envie cada matéria com todos os campos exigidos; a validação recusa o que estiver incompleto ou duplicado.',
    'Sugira imagem só com origem e licença verificáveis; o PortalUP nunca anexa imagem sozinho.',
]
