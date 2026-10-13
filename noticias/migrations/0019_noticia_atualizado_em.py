from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('noticias', '0018_rede_noticias'),
    ]

    operations = [
        migrations.AddField(
            model_name='noticia',
            name='atualizado_em',
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
