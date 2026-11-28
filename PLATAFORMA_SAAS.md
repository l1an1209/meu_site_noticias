# PortalUP: plataforma SaaS de portais de notícias

**Atualizado em:** 28/11/2026, branch `redesign/design-system`.
**Estado:** 447 testes passando. Nada disto está em produção: sem push, sem deploy e sem migration no Postgres do Render.

Este arquivo descreve o produto como ele está agora. O histórico da rede de notícias e da auditoria de outubro fica em `DOCUMENTO_ESTADO_ATUAL_PORTALUP.md`.

---

## 1. Arquitetura

Monólito Django 5.2 (WSGI, gunicorn), multi-tenant por banco compartilhado e isolamento lógico por `portal_id`.

- **Tenant pelo Host:** `{slug}.portalnoticias.com.br`, ou `custom_domain` quando o plano permite. O `TenantMiddleware` define `request.portal`, e os managers de conteúdo filtram por portal automaticamente.
- **Três áreas:**
  - Site público do portal (`noticias`).
  - Painel do cliente em `/app/`.
  - Painel da plataforma em `/master/`, só para superuser.
- **Planos e recursos:** `plataforma/recursos.py` é a fonte única. Views, templates, site público e Master consultam `tem_recurso(portal, codigo)`.
- **Temas do site:** `plataforma/temas.py` mais `static/css/temas.css`, com o tema como classe no `<body>`.

### Por que monólito e não microsserviços

Para dezenas ou poucas centenas de portais, um monólito bem isolado é mais barato, mais rápido de evoluir e mais fácil de manter seguro. Os pontos de escala estão preparados por variável de ambiente (seção 4). Os sinais de que é hora de separar algo estão na seção 7.

---

## 2. Planos e recursos (entitlements)

| Recurso | Gratuito | Start | Pro | Premium |
|---|:-:|:-:|:-:|:-:|
| Site sem a marca PortalUP | — | ✓ | ✓ | ✓ |
| Estatísticas de audiência | — | ✓ | ✓ | ✓ |
| Equipe editorial (editor, autor, moderador) | — | — | ✓ | ✓ |
| Envios de leitores | — | — | ✓ | ✓ |
| SEO avançado | — | — | ✓ | ✓ |
| Temas premium (Editorial, Revista, Ágil) | — | — | ✓ | ✓ |
| Publicidade própria (anúncios, campanhas, AdSense) | — | — | — | ✓ |
| Conteúdo exclusivo para assinantes | — | — | — | ✓ |
| Domínio próprio | — | — | — | ✓ |
| Suporte prioritário | — | — | — | ✓ |

Os **limites numéricos** (pessoas na equipe, armazenamento e notícias por mês) vêm dos campos do plano e são aplicados no painel.

Tudo é editável em **Master → Planos**: preço, limites e recursos por checkbox. Em **Master → Portais → portal** é possível conceder recursos extras a um cliente específico e configurar o domínio próprio. As duas ações ficam registradas na auditoria.

### Onde cada regra é aplicada

- **Tela fora do plano:** responde 403 com uma página de upgrade, no GET e no POST. A sidebar mostra cadeado no item.
- **Site público:**
  - Envio de leitores e área exclusiva respondem 404 sem o recurso.
  - Anúncio, campanha e AdSense do próprio portal só aparecem com "publicidade própria". A publicidade da rede segue a política do Master.
  - O selo "Feito com PortalUP" aparece no plano sem "remover marca".
  - Domínio próprio sem o recurso redireciona para o endereço da plataforma.
- **Tema premium:** o servidor recusa, inclusive em POST forçado. Em downgrade, o site volta ao Clássico sem apagar a escolha do cliente.

### Legado

Portal **sem plano** ou no plano `inicial` mantém **acesso completo**, para nenhum dos portais atuais perder o que usa no dia do deploy. O Master mostra o aviso "N portais em modo legado". Atribua o plano certo a cada um quando quiser aplicar os limites.

---

## 3. Segurança

O que já existe, e se manteve:
- **Isolamento por tenant:** testes de isolamento e o portal resolvido sempre pelo Host, nunca pela URL.
- **Proteção de acesso:** CSRF, throttle de login e de ações sensíveis, e HTML de anúncio sanitizado.
- **Configuração segura por padrão:** JSON-LD escapado, `DEBUG` desligado por padrão, e HSTS, cookies seguros e redirect HTTPS em produção.
- **Webhook Kiwify:** autenticado por assinatura.

Novo nesta etapa:
- `/healthz` sem segredo e sem versão.
- Recursos de plano conferidos no servidor, nunca só escondidos na tela.
- Sentry configurado com `send_default_pii=False`.

### Recomendações pendentes, em ordem

1. **2FA para superusers.** Uma conta Master comprometida injeta script em todos os portais pela configuração de monetização.
2. **Throttle e caminho do `/admin/` do Django.** Restringir ou mover o endereço, e aplicar o mesmo throttle do login do site.
3. **CSP com `script-src`.** Exige listar Bootstrap, Lucide, Font Awesome, AdSense e Meta Pixel. Precisa de um ciclo dedicado de teste.

---

## 4. Infraestrutura (tudo opcional por variável)

| Variável | Efeito | Recomendação |
|---|---|---|
| `REDIS_URL` | Cache único entre workers: throttle de login e cache por portal deixam de ser por processo | **Necessário** antes de subir mais de 1 worker |
| `AWS_STORAGE_BUCKET_NAME`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_S3_ENDPOINT_URL`, `AWS_S3_REGION_NAME`, `AWS_S3_CUSTOM_DOMAIN` | Mídia em S3, Cloudflare R2 ou Backblaze B2 | **Crítico** se o Render não tiver disco persistente: sem ele, uploads somem a cada deploy |
| `SENTRY_DSN`, `SENTRY_TRACES_SAMPLE_RATE` | Erros e lentidão no Sentry | Recomendado |
| `LOG_LEVEL` | Nível dos logs no stdout | `INFO` |
| `WHITENOISE_MAX_AGE` | Cache dos estáticos (padrão: 1 dia) | Manter |
| `BACKUP_DIR` | Pasta do `backup_dados` | Disco persistente ou volume |

O CSS e o JS saem com `?v=<hash>` (tag `static_v`), então o navegador nunca usa versão velha depois de um deploy. O WhiteNoise serve os estáticos com gzip.

### Backups

- **Banco:** backups do provedor (Render Postgres) como base.
- **Backup lógico portátil:** `py -3 manage.py backup_dados`, um JSON `.gz` com rotação de 14 cópias. Para restaurar num banco vazio e migrado: `loaddata`.
- **Mídia:** versionamento ou replicação no bucket, quando migrar para S3/R2.

### Monitoramento

- **Monitor externo:** UptimeRobot ou o health check do Render em `GET /healthz`, que responde 200 ou 503.
- **Erros:** Sentry.
- **Operação:** a página Saúde do sistema no Master.

---

## 5. Desempenho e SEO

### Desempenho

- **Cache da home por portal:** chaves `tenant:{id}:…`. Com Redis, o cache passa a ser compartilhado entre workers.
- **Armazenamento por portal:** fica em cache por 15 minutos nas telas. Antes, o Master percorria todos os arquivos de todos os portais a cada visita. O limite no upload sempre recalcula.

### SEO

- **Por portal:** sitemap, `robots.txt`, canonical e `og:url` próprios, JSON-LD `NewsMediaOrganization` e `dateModified`.
- **SEO avançado no painel:** título, descrição e imagem social são recurso do Pro.

---

## 6. Implantação (quando autorizar)

1. **Backup do Postgres do Render** e `backup_dados` no ambiente atual.
2. **Ensaiar as migrations numa cópia do Postgres.** O PostgreSQL 16 está instalado nesta máquina e serve para isso. As pendentes em produção:
   - `plataforma`: `0014` a `0018`
   - `noticias`: `0017` a `0019`

   Todas são aditivas.
3. **Configurar as variáveis no Render:** no mínimo, decidir onde fica a mídia (disco persistente ou bucket). `REDIS_URL` e `SENTRY_DSN` são recomendados.
4. **Build:** `pip install -r requirements.txt && python manage.py collectstatic --noinput && python manage.py migrate --noinput`.
5. **Smoke test:**
   - `/healthz`
   - Login no Master → Planos, conferindo o aviso de portais legado.
   - Um portal de cada plano: painel, Meu plano, Personalização → Layout e site público.
   - O checkout de um plano.
6. **Cron:**
   - `publicar_rede_agendada` e `distribuir_rede_pendente` a cada 5 minutos.
   - `expirar_leituras` e `backup_dados` uma vez por dia.
7. **Reversão:**
   - **Código:** deploy do commit `a7d9753` (o `master` atual).
   - **Schema:** todas as migrations são aditivas. Se já houver dados novos, mantenha as colunas e só volte o código.

---

## 7. Próximos passos sugeridos

### Produto, por impacto em venda

1. **Kiwify ponta a ponta.** O webhook já cria e atualiza assinaturas. Falta mapear upgrade e downgrade de plano para `Portal.plano` automaticamente e cadastrar os `checkout_url` reais.
2. **Agendamento de notícias e rascunhos no painel do cliente.** Hoje salvar publica na hora.
3. **Editor de texto rico** com imagens no corpo da matéria.
4. **Newsletter por portal:** captura de e-mails e envio das principais notícias. É um recurso forte para os planos Pro e Premium.
5. **Otimização de imagens:** WebP e tamanhos responsivos no upload.
6. **LGPD:** exportação e exclusão de dados de leitores sob pedido, e uma página de cookies.

### Sinais para separar componentes

- **Fila (Celery ou RQ com Redis):** quando a distribuição da rede passar de algumas centenas de portais por matéria, ou quando os e-mails transacionais começarem a atrasar respostas.
- **CDN na frente de mídia e estáticos:** quando a banda do Render pesar na conta.
- **Réplica de leitura do Postgres:** quando as consultas de audiência e analytics disputarem o banco com o painel.
