"""Vitrine comercial: Start, Pro e Premium; gratuito preservado fora da oferta pública.

- Adiciona `Plano.exibir_na_vitrine` (padrão: sim).
- Gratuito e Inicial (legado) saem da vitrine. Nada é apagado: os portais que
  já estão nesses planos continuam iguais, e o Master pode reexibir o gratuito.
- Premium: R$ 69,90 -> R$ 99,90.
- Textos de vitrine com nomes antigos (Básico/Profissional) corrigidos.

Cada atualização só acontece se o valor atual ainda for o antigo conhecido,
para não sobrescrever o que o Master já tenha editado. Reversível.
"""
from decimal import Decimal

from django.db import migrations, models

ANTIGO = {
    'basico': {
        'descricao': 'Portal de notícias da sua cidade, com painel completo.',
        'recursos': 'Site com a identidade da cidade\nPainel para publicar notícias\nFotos e vídeos\n1 administrador\n1 GB de mídia',
    },
    'profissional': {
        'descricao': 'Para redações que publicam todo dia.',
        'recursos': 'Tudo do Básico\nEquipe com editores e autores\nEnvios da comunidade\nSEO e aparência avançados\n5 GB de mídia',
    },
    'premium': {
        'descricao': 'Marca completa, mídia e publicidade no seu domínio futuro.',
        'recursos': 'Tudo do Profissional\nPublicidade no site\nMais usuários da equipe\nPrioridade no suporte\n15 GB de mídia',
    },
}

NOVO = {
    'basico': {
        'descricao': 'Para quem quer ter o próprio portal de notícias, com a sua marca.',
        'recursos': (
            'Portal com o seu nome, logo e cores\n'
            'Painel de publicação com foto, vídeo e galeria\n'
            'Estatísticas de audiência\n'
            'Sem o selo “Feito com PortalUP”\n'
            'Até 3 administradores\n'
            '1 GB de mídia'
        ),
    },
    'profissional': {
        'descricao': 'Para jornalistas e pequenas redações que publicam com frequência.',
        'recursos': (
            'Tudo do Start\n'
            'Equipe com editores, autores e moderadores\n'
            'Envios de leitores\n'
            'SEO avançado\n'
            'Temas premium\n'
            'Até 8 pessoas e 5 GB de mídia'
        ),
    },
    'premium': {
        'descricao': 'Para veículos, equipes e empresas que querem todos os recursos comerciais.',
        'recursos': (
            'Tudo do Pro\n'
            'Publicidade própria e AdSense do portal\n'
            'Conteúdo exclusivo para assinantes\n'
            'Domínio próprio\n'
            'Suporte prioritário\n'
            'Até 15 pessoas e 15 GB de mídia'
        ),
    },
}

PRECO_PREMIUM_ANTIGO = Decimal('69.90')
PRECO_PREMIUM_NOVO = Decimal('99.90')


def _trocar_textos(Plano, de, para):
    for codigo, valores in para.items():
        plano = Plano.objects.filter(codigo=codigo).first()
        if plano is None:
            continue
        mudou = []
        for campo, valor in valores.items():
            atual = (getattr(plano, campo) or '').replace('\r\n', '\n').strip()
            if atual == de[codigo][campo].strip():
                setattr(plano, campo, valor)
                mudou.append(campo)
        if mudou:
            plano.save(update_fields=mudou)


def aplicar(apps, schema_editor):
    Plano = apps.get_model('plataforma', 'Plano')
    Plano.objects.filter(codigo__in=['gratuito', 'inicial']).update(exibir_na_vitrine=False)
    Plano.objects.filter(codigo='premium', preco_mensal=PRECO_PREMIUM_ANTIGO).update(
        preco_mensal=PRECO_PREMIUM_NOVO,
    )
    _trocar_textos(Plano, ANTIGO, NOVO)


def reverter(apps, schema_editor):
    Plano = apps.get_model('plataforma', 'Plano')
    Plano.objects.filter(codigo='premium', preco_mensal=PRECO_PREMIUM_NOVO).update(
        preco_mensal=PRECO_PREMIUM_ANTIGO,
    )
    _trocar_textos(Plano, NOVO, ANTIGO)


class Migration(migrations.Migration):

    dependencies = [
        ('plataforma', '0022_motor_seo_inteligencia'),
    ]

    operations = [
        migrations.AddField(
            model_name='plano',
            name='exibir_na_vitrine',
            field=models.BooleanField(
                default=True,
                help_text=(
                    'Desmarcado: o plano some da página inicial, de /comece/ e do cadastro público, '
                    'mas continua valendo para os portais que já estão nele.'
                ),
                verbose_name='Mostrar na página comercial',
            ),
        ),
        migrations.RunPython(aplicar, reverter),
    ]
