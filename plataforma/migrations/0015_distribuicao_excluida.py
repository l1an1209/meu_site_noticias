from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('plataforma', '0014_rede_noticias'),
    ]

    operations = [
        migrations.AlterField(
            model_name='distribuicaonoticia',
            name='status',
            field=models.CharField(
                choices=[
                    ('pendente', 'Pendente'),
                    ('processando', 'Processando'),
                    ('publicado', 'Publicado'),
                    ('falhou', 'Falhou'),
                    ('retirada', 'Retirada'),
                    ('excluida', 'Excluída pelo portal'),
                ],
                db_index=True,
                default='pendente',
                max_length=16,
            ),
        ),
    ]
