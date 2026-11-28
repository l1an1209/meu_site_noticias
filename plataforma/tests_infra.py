"""Infraestrutura: health check, backup lógico e cache do armazenamento."""
import gzip
import json
import tempfile
from io import StringIO
from pathlib import Path
from unittest import mock

from django.core.management import call_command
from django.test import TestCase, override_settings

from plataforma.models import Portal

LOCMEM = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'infra-tests'}}


@override_settings(ALLOWED_HOSTS=['*'], CACHES=LOCMEM)
class HealthzTests(TestCase):
    def test_saudavel_responde_200_sem_segredo(self):
        resp = self.client.get('/healthz', HTTP_HOST='localhost')
        self.assertEqual(resp.status_code, 200)
        corpo = resp.json()
        self.assertEqual(corpo['status'], 'ok')
        self.assertEqual(corpo['checks'], {'banco': 'ok', 'cache': 'ok'})
        self.assertNotIn('version', json.dumps(corpo).lower())
        self.assertIn('no-cache', resp.get('Cache-Control', ''))

    def test_banco_fora_responde_503(self):
        with mock.patch('plataforma.views_health.connection') as conn:
            conn.cursor.side_effect = RuntimeError('sem banco')
            resp = self.client.get('/healthz', HTTP_HOST='localhost')
        self.assertEqual(resp.status_code, 503)
        self.assertEqual(resp.json()['checks']['banco'], 'falhou')

    def test_so_get(self):
        self.assertEqual(self.client.post('/healthz', HTTP_HOST='localhost').status_code, 405)


class BackupDadosTests(TestCase):
    def test_gera_json_gz_legivel_e_rotaciona(self):
        Portal.objects.create(nome='Portal Backup', slug='portal-backup', status=Portal.STATUS_ATIVO)
        with tempfile.TemporaryDirectory() as pasta:
            with override_settings(BACKUP_DIR=pasta):
                for _ in range(3):
                    call_command('backup_dados', manter=2, stdout=StringIO())
                arquivos = sorted(Path(pasta).glob('portalup-*.json.gz'))
                self.assertLessEqual(len(arquivos), 2)
                with gzip.open(arquivos[-1], 'rt', encoding='utf-8') as fh:
                    dados = json.load(fh)
        modelos = {item['model'] for item in dados}
        self.assertIn('plataforma.portal', modelos)
        self.assertIn('plataforma.plano', modelos)
        self.assertNotIn('sessions.session', modelos)
        self.assertTrue(any(i['model'] == 'plataforma.portal' and i['fields']['slug'] == 'portal-backup' for i in dados))


@override_settings(CACHES=LOCMEM)
class StorageCacheTests(TestCase):
    def test_tela_usa_cache_e_limite_recalcula(self):
        from django.core.cache import cache
        from plataforma import metrics

        cache.clear()
        portal = Portal.objects.create(nome='Portal Disco', slug='portal-disco', status=Portal.STATUS_ATIVO)
        with mock.patch.object(metrics, '_calcular_storage', side_effect=[100, 200, 300]) as calc:
            self.assertEqual(metrics.storage_bytes_portal(portal), 100)
            self.assertEqual(metrics.storage_bytes_portal(portal), 100)  # cache
            self.assertEqual(metrics.storage_bytes_portal(portal, fresco=True), 200)
            self.assertEqual(metrics.storage_bytes_portal(portal), 200)  # cache atualizado
        self.assertEqual(calc.call_count, 2)
