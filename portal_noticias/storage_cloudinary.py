"""Mídia (uploads) no Cloudinary: plano gratuito, sem cartão, com CDN.

Ativado só quando a variável CLOUDINARY_URL existe (ver settings.py). Sem ela,
a mídia continua no disco local (MEDIA_ROOT), como sempre.

O nome gravado no banco é o mesmo do disco (ex.: portais/x/noticias/abc.jpg).
No Cloudinary ele vira o public_id "<prefixo>/portais/x/noticias/abc" para
imagem e vídeo, ou "<prefixo>/portais/x/arquivo.pdf" para os demais arquivos.
Assim, copiar a mídia atual para o Cloudinary não exige mexer no banco.
"""
import posixpath
import urllib.request

import cloudinary
import cloudinary.api
import cloudinary.exceptions
import cloudinary.uploader
import cloudinary.utils
from django.core.files.base import ContentFile
from django.core.files.storage import Storage
from django.utils.deconstruct import deconstructible

EXT_IMAGEM = {
    '.jpg', '.jpeg', '.png', '.gif', '.webp', '.avif', '.bmp', '.ico', '.svg',
    '.tif', '.tiff', '.heic', '.heif',
}
EXT_VIDEO = {
    '.mp4', '.mov', '.webm', '.m4v', '.avi', '.mkv', '.ogv', '.3gp',
    '.mp3', '.wav', '.ogg', '.m4a', '.aac',
}
# Formatos em que vale entregar no melhor formato/qualidade para o navegador.
EXT_OTIMIZAVEL = {'.jpg', '.jpeg', '.png', '.webp', '.avif', '.heic', '.heif', '.bmp', '.tif', '.tiff'}


def _normalizar(name):
    return str(name).replace('\\', '/').lstrip('/')


def tipo_recurso(name):
    ext = posixpath.splitext(_normalizar(name))[1].lower()
    if ext in EXT_IMAGEM:
        return 'image'
    if ext in EXT_VIDEO:
        return 'video'
    return 'raw'


@deconstructible
class CloudinaryStorage(Storage):
    def __init__(self, prefixo='portalup', otimizar=True):
        self.prefixo = (prefixo or '').strip('/')
        self.otimizar = otimizar
        # Lê CLOUDINARY_URL do ambiente (o settings já carregou o .env).
        cloudinary.reset_config()
        cloudinary.config(secure=True)

    # --- mapeamento nome do Django -> Cloudinary ---
    def public_id(self, name):
        nome = _normalizar(name)
        if tipo_recurso(nome) != 'raw':
            nome = posixpath.splitext(nome)[0]
        return f'{self.prefixo}/{nome}' if self.prefixo else nome

    def _formato(self, name):
        if tipo_recurso(name) == 'raw':
            return None
        return posixpath.splitext(_normalizar(name))[1].lstrip('.').lower() or None

    # --- API de Storage ---
    def _save(self, name, content):
        name = _normalizar(name)
        tipo = tipo_recurso(name)
        if hasattr(content, 'seek'):
            content.seek(0)
        arquivo = getattr(content, 'file', content)
        opcoes = dict(
            public_id=self.public_id(name),
            resource_type=tipo,
            overwrite=True,
            invalidate=True,
            unique_filename=False,
            use_filename=False,
        )
        if tipo == 'video':
            cloudinary.uploader.upload_large(arquivo, **opcoes)
        else:
            cloudinary.uploader.upload(arquivo, **opcoes)
        return name

    def _open(self, name, mode='rb'):
        if 'w' in mode or 'a' in mode or '+' in mode:
            raise ValueError('CloudinaryStorage só abre arquivos para leitura.')
        with urllib.request.urlopen(self._url_original(name), timeout=30) as resp:  # noqa: S310 (URL do próprio Cloudinary)
            dados = resp.read()
        return ContentFile(dados, name=name)

    def exists(self, name):
        try:
            cloudinary.api.resource(self.public_id(name), resource_type=tipo_recurso(name))
            return True
        except cloudinary.exceptions.NotFound:
            return False

    def public_ids_existentes(self):
        """Todos os public_ids sob o prefixo, em poucas chamadas (lotes de 500).

        Usado na cópia em massa para não gastar uma chamada da Admin API por
        arquivo (o plano gratuito limita essas chamadas por hora).
        """
        ids = set()
        base = f'{self.prefixo}/' if self.prefixo else ''
        for tipo in ('image', 'video', 'raw'):
            cursor = None
            while True:
                opcoes = dict(type='upload', resource_type=tipo, prefix=base, max_results=500)
                if cursor:
                    opcoes['next_cursor'] = cursor
                resp = cloudinary.api.resources(**opcoes)
                ids.update(r['public_id'] for r in resp.get('resources', []))
                cursor = resp.get('next_cursor')
                if not cursor:
                    break
        return ids

    def delete(self, name):
        if not name:
            return
        cloudinary.uploader.destroy(self.public_id(name), resource_type=tipo_recurso(name), invalidate=True)

    def size(self, name):
        info = cloudinary.api.resource(self.public_id(name), resource_type=tipo_recurso(name))
        return int(info.get('bytes') or 0)

    def _url_original(self, name):
        return cloudinary.utils.cloudinary_url(
            self.public_id(name), resource_type=tipo_recurso(name), format=self._formato(name), secure=True,
        )[0]

    def url(self, name):
        if not name:
            return ''
        opcoes = {}
        ext = posixpath.splitext(_normalizar(name))[1].lower()
        if self.otimizar and tipo_recurso(name) == 'image' and ext in EXT_OTIMIZAVEL:
            opcoes = {'fetch_format': 'auto', 'quality': 'auto'}
        return cloudinary.utils.cloudinary_url(
            self.public_id(name), resource_type=tipo_recurso(name), format=self._formato(name),
            secure=True, **opcoes,
        )[0]
