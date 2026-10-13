import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('noticias', '0018_rede_noticias'),
        ('plataforma', '0015_distribuicao_excluida'),
    ]

    operations = [
        migrations.CreateModel(
            name='LeituraDiaria',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('dia', models.DateField(db_index=True)),
                ('tipo', models.CharField(max_length=16)),
                ('origem', models.CharField(max_length=16)),
                ('dispositivo', models.CharField(max_length=16)),
                ('referencia', models.CharField(blank=True, max_length=80)),
                ('visualizacoes', models.PositiveIntegerField(default=0)),
                ('visitas', models.PositiveIntegerField(default=0)),
                ('noticia', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='leituras_diarias', to='noticias.noticia')),
                ('portal', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='leituras_diarias', to='plataforma.portal')),
            ],
            options={
                'verbose_name': 'Leitura diária',
                'verbose_name_plural': 'Leituras diárias',
            },
        ),
        migrations.AddConstraint(
            model_name='leituradiaria',
            constraint=models.UniqueConstraint(fields=('portal', 'dia', 'tipo', 'origem', 'dispositivo', 'referencia'), name='uniq_leitura_diaria_recorte'),
        ),
    ]
