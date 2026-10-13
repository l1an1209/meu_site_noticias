import django.db.models.deletion
import noticias.image_utils
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('plataforma', '0016_leitura_diaria'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='PreferenciaAnuncio',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('top', models.BooleanField(default=True)),
                ('sidebar', models.BooleanField(default=True)),
                ('article', models.BooleanField(default=True)),
                ('feed', models.BooleanField(default=True)),
                ('mobile', models.BooleanField(default=True)),
                ('rodape', models.BooleanField(default=False)),
                ('portal', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='preferencia_anuncio', to='plataforma.portal')),
            ],
            options={
                'verbose_name': 'Posições de anúncio',
                'verbose_name_plural': 'Posições de anúncio',
            },
        ),
        migrations.CreateModel(
            name='CampanhaLocal',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('anunciante', models.CharField(max_length=120)),
                ('titulo', models.CharField(max_length=140)),
                ('posicao', models.CharField(choices=[('top', 'Topo'), ('sidebar', 'Lateral'), ('article', 'Dentro da notícia'), ('feed', 'Entre notícias'), ('rodape', 'Rodapé')], max_length=16)),
                ('inicio', models.DateField()),
                ('fim', models.DateField()),
                ('url_destino', models.URLField()),
                ('imagem', models.ImageField(blank=True, null=True, upload_to=noticias.image_utils.upload_path_anuncio)),
                ('status', models.CharField(choices=[('rascunho', 'Rascunho'), ('em_analise', 'Em análise'), ('aprovada', 'Aprovada'), ('recusada', 'Recusada'), ('encerrada', 'Encerrada')], db_index=True, default='em_analise', max_length=16)),
                ('impressoes', models.PositiveIntegerField(default=0)),
                ('cliques', models.PositiveIntegerField(default=0)),
                ('motivo', models.CharField(blank=True, max_length=200)),
                ('criado_em', models.DateTimeField(auto_now_add=True)),
                ('atualizado_em', models.DateTimeField(auto_now=True)),
                ('criado_por', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='campanhas_criadas', to=settings.AUTH_USER_MODEL)),
                ('decidido_por', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='campanhas_decididas', to=settings.AUTH_USER_MODEL)),
                ('portal', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='campanhas_locais', to='plataforma.portal')),
            ],
            options={
                'verbose_name': 'Campanha local',
                'verbose_name_plural': 'Campanhas locais',
                'ordering': ['-criado_em'],
            },
        ),
    ]
