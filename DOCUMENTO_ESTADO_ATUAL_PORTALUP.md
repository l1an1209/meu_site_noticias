# Estado atual do PortalUP

**Data da auditoria:** 12 de outubro de 2026  
**Repositório:** `C:\sites\portal_noticias`  
**Commit de base:** `a7d9753` (`Adaptive Engine: conecta sugestoes a experimentos`), alinhado com `origin/master`  
**Branch deste trabalho:** `evolucao/rede-nacional`  
**Atualização em 12/10/2026, após a auditoria:** o isolamento do cache da home foi corrigido no commit `8b0a0f2`. A confirmação de cidade e UF para cadastros novos entrou no commit `bfa0088`. Nada foi implantado em produção. O restante deste arquivo descreve o estado lido antes dessas duas correções, salvo a seção 12.  
**Escopo desta etapa:** somente leitura de código, contagem no banco local e execução dos testes. Nenhuma funcionalidade, migration, preço, portal ou registro foi alterado.

Documento anterior, desatualizado em relação a este commit: `DOCUMENTACAO_TECNICA_SAAS.md` (16 de setembro de 2026, 152 testes). Este arquivo substitui o mapa de estado para a evolução da rede nacional.

---

## 1. O que esta auditoria conseguiu e o que não conseguiu ver

| Item | Resultado verificado nesta máquina |
|------|--------------------------------------|
| Código, URLs, models, migrations, testes | Lido no working tree de `a7d9753` |
| Testes automatizados | **332 testes, OK**, em 82,7 s, Django **5.1.6** |
| Banco local | SQLite `db.sqlite3` (774 KB, gravado em 28/09/2026) |
| Arquivo `.env` | **Ausente.** Sem `DATABASE_URL`, `RESEND_API_KEY` ou `KIWIFY_WEBHOOK_SECRET` locais |
| 56 portais de produção | **Não estão neste banco.** O SQLite local tem **1 portal** |
| Quatro erros de e-mail do painel de produção | **Não reproduzidos aqui.** O log local tem 0 falhas e 1 envio marcado como enviado |
| Preço cobrado na Kiwify versus preço exibido | **Não conferido.** Os planos locais não têm `checkout_url` nem IDs Kiwify |

O backup feito antes de qualquer passo que pudesse tocar o arquivo local está em:

`C:\sites\backups\auditoria-rede-2026-10-12\db.sqlite3`

A suíte do Django criou e destruiu um banco de teste separado. O `db.sqlite3` original não foi migrado, apagado nem regravado por esta auditoria. Há também um backup antigo só de código em `C:\sites\backups\pre-saas-v1_2026-09-14_123436`. Esse backup **não** contém os dados atuais de produção.

**Consequência:** qualquer migration, correção de e-mail ou conferência de funil em produção depende de um dump do Postgres do Render e das variáveis reais, obtidos fora deste workspace. Não dá para declarar os 56 portais preservados a partir daqui, porque eles não estão neste disco.

---

## 2. Arquitetura

Monólito Django (WSGI). Um processo, um banco, isolamento lógico por `portal_id`. Não há Celery, Redis, fila nem API REST genérica.

Entrada: `manage.py`, `portal_noticias.wsgi:application`. O `Procfile` usa gunicorn. `asgi.py` existe e não é o processo de produção.

Apps instalados: `django.contrib.*` (admin, auth, contenttypes, sessions, messages, staticfiles, sitemaps), `plataforma`, `noticias`.

Dependências pinadas em `requirements.txt`: Django **5.2.4**, gunicorn, WhiteNoise, dj-database-url, Pillow, psycopg / psycopg2-binary. O interpretador que rodou os testes nesta máquina é **Django 5.1.6**. A suíte passou nessa versão. A versão instalada no Render não está no repositório.

Idioma e fuso: `pt-br`, `America/Porto_Velho`, `USE_TZ = True`.

Sem `DATABASE_URL`, o settings usa SQLite em `BASE_DIR / 'db.sqlite3'`. Com `DATABASE_URL`, usa Postgres (`dj_database_url`, SSL ligado por padrão).

### Fluxo HTTP

1. Security → WhiteNoise → Session → Common → CSRF → Auth.
2. `plataforma.middleware.TenantMiddleware` resolve o tenant pelo Host e grava `request.portal`, `request.membership` e o contexto dos managers.
3. `SecurityHeadersMiddleware` acrescenta cabeçalhos. A política de permissão inclui `geolocation=(self)`. Não há código de sugestão de cidade usando geolocalização.
4. `/` no host da plataforma renderiza a landing. `/` no host do tenant renderiza o jornal.
5. Conteúdo público fica em `noticias`. Painel do cliente em `/app/`. Painel Master em `/master/`. Webhook em `/webhooks/kiwify/`.

### Tenant

Implementação: `plataforma.resolvers`.

1. Host sem porta, em minúsculas.
2. Se `Portal.custom_domain` coincidir, esse portal é o tenant.
3. Host de plataforma ou local (`PLATFORM_HOSTS`, `localhost`, `127.0.0.1`, `testserver`, labels `www` / `admin` / `plataforma`) não tem tenant.
4. Nos demais hosts, o primeiro label é o slug: `{slug}.{TENANT_BASE_DOMAIN}`.

`TENANT_BASE_DOMAIN` padrão: `portalnoticias.com.br`.  
Hosts de plataforma no código: `portalnoticias.com.br`, `www.portalnoticias.com.br`, `meu-site-noticias.onrender.com`.

`User` do Django é global. O vínculo operacional é `Membership` (`usuario` + `portal` + papel). `noticias.Perfil` é 1:1 com `User` e não tem `portal_id`.

Conteúdo (`Categoria`, `Noticia`, `Contribuicao`, `Anuncio`) usa `TenantManager` (`objects`) e `all_objects` (sem filtro). Com portal no request, o manager filtra `portal_id`. Sem portal em HTTP, o queryset fica vazio. Fora de request (shell, migration) não filtra.

Portal com `status != ativo`: público e `/app/` recebem 403, com exceção de webhook, `/comece` e superuser.

---

## 3. Modelos

### `plataforma`

| Modelo | Papel |
|--------|--------|
| `Plano` | Código, nome, preço mensal, limites, IDs e `checkout_url` da Kiwify |
| `Portal` | Tenant: nome, slug, domínio, cidade, estado, região, identidade visual, SEO, AdSense, plano, cliente, status, pagamento, `setup_concluido` |
| `Membership` | Papéis `admin`, `editor`, `autor`, `moderador` |
| `Cliente` | Nome, e-mail único, telefone, status |
| `Assinatura` | Cliente, portal (1:1), plano, status, IDs Kiwify, origem |
| `ConfiguracaoMonetizacao` | Política global de publicidade (uma linha, só o Master) |
| `WebhookEvent` | Payload Kiwify, status, tentativas. Unique `(provedor, tipo, id_externo)` |
| `EmailLog` | Destinatário, tipo, status, erro, tentativas. Sem corpo e sem segredo |
| `AnalyticsSession` / `AnalyticsEvent` | Funil comercial da plataforma |
| `AuditLog` | Ações, inclusive o checklist de primeiro acesso |
| `ConversaAjuda` / `MensagemAjuda` | Central de atendimento |
| `AdaptiveExperiment` | Experimentos sugeridos pelo motor adaptativo |

`Portal` já tem `cidade`, `estado`, `regiao`, `endereco`, `latitude`, `longitude`, logo, favicon, cores e `setup_concluido`. Portais criados antes da migration `0007` ficaram com `setup_concluido=True`.

Status de portal: `ativo`, `inativo`, `bloqueado`.  
Pagamento: `cortesia`, `gratuito`, `pago`, `pendente`, `atrasado`.  
Assinatura: `aguardando_pagamento`, `ativa`, `pagamento_pendente`, `atrasada`, `cancelada`, `bloqueada`.

### `noticias`

| Modelo | Isolamento |
|--------|------------|
| `Categoria` | FK `portal`, unique `(portal, slug)` |
| `Noticia` | FK `portal`, categoria, visualizações, destaque, `criado_por` |
| `NoticiaImagem` | Via notícia |
| `Contribuicao` / `ContribuicaoImagem` | FK `portal` |
| `Anuncio` | FK `portal` |
| `Comentario` / `Curtida` | Via notícia |
| `Perfil` | Global, 1:1 com `User` |

`Noticia` **não** tem origem, status de distribuição, notícia-mãe nem flag de conteúdo compartilhado. Não existe modelo de notícia central.

### Migrations presentes

`plataforma`: `0001` a `0013` (`0013_adaptive_experiment` é a última).  
`noticias`: `0001` a `0016`.

Nenhuma migration nova foi criada nesta auditoria.

---

## 4. URLs principais

Raiz (`portal_noticias/urls.py`):

- `admin/`
- `webhooks/kiwify/`
- `a/collect/` coleta de analytics
- `comece/`, `comece/<codigo>/` checkout do plano
- `privacidade/`, `termos/`, `contato/`
- `sitemap.xml`, `robots.txt`, `ads.txt`
- `app/` painel do cliente
- `master/` painel Master
- `''` site público e autenticação

`/app/` (`plataforma/urls.py`): dashboard, `comecar/`, `ativar/`, notícias, categorias, fotos, vídeos, galeria, envios, autores, usuários, publicidade, assinatura, SEO, aparência, configurações, ajuda.

`/master/` (`plataforma/urls_master.py`): home, busca, saúde, configurações, teste de e-mail, webhooks, auditoria, analytics, experimentos, clientes, portais, assinaturas, monetização, planos, atendimento.

Público (`noticias/urls.py`): jornal, vídeos, experiência, clima, exclusivo, notícia, curtir, comentar, categoria, contribuir, entrar, cadastro, senha, conta, selecionar portal, PWA, `painel/` (alias de envios).

---

## 5. Onboarding que já existe

Há dois caminhos. Nenhum pede confirmação de geolocalização nem sugere o nome a partir da cidade.

**Gratuito** (`/app/comecar/` no host da plataforma, `CadastroPortalForm`):

- Pede nome da pessoa, e-mail, senha, nome do portal, subdomínio, cidade e estado.
- Cidade e estado são texto livre, obrigatórios na validação, sem sugestão automática.
- `provisionar_portal_gratuito` cria Cliente, Portal, categoria, User, Membership e Assinatura.
- Grava `setup_concluido=True` na hora.
- Grava `AuditLog` `primeiro_acesso`.
- Envia boas-vindas. Se a Resend rejeitar, o log fica `falhou` e o portal continua criado.

**Pago** (webhook Kiwify autenticado):

- Cria o portal com `setup_concluido=False` e nome provisório.
- `/app/comecar/` no host do tenant pede só nome e slug (`PortalOnboardingForm`) e então marca o setup como concluído e abre o primeiro acesso.

**Checklist de primeiro acesso** (`plataforma/services/primeiro_acesso.py`), só enquanto existir a marca `primeiro_acesso` e ainda não existir `primeiro_compartilhou`:

1. Identidade (aparência)
2. Categorias
3. Primeira notícia
4. Ver o portal
5. Compartilhar

Isso vale para cadastros que recebem a marca. Não reabre portais antigos. O fluxo gratuito já nasce com setup concluído e entra nesse checklist. O fluxo pago entra depois de nome e slug.

Não há passo de “receber notícia compartilhada”, porque distribuição central ainda não existe.

---

## 6. Distribuição de notícias

Não existe. Cada `Noticia` pertence a um único portal. O Master não tem ferramenta para publicar uma vez e replicar por cidade, estado, região ou conjunto de portais.

O que existe e deve ser preservado: o dono cria e edita as próprias notícias em `/app/noticias/`, com os papéis atuais (admin, editor, autor). Autor vê só as notícias com `criado_por` igual ao usuário, exceto superuser.

---

## 7. Identidade

Cada portal tem nome, slogan, cores, logo, favicon, imagem de compartilhamento, endereço, redes e textos de SEO. O contexto público (`noticias.context_processors.site_context` + `plataforma.identity`) usa esses campos. O visitante do jornal não precisa passar pela marca PortalUP para ler o site do tenant.

AdSense no HTML do portal só entra se `portal.adsense_client_id` estiver preenchido. `ADSENSE_PLATFORM_CLIENT_ID` está no settings e não foi encontrado ligado ao HTML do jornal.

---

## 8. Métricas e funil

### O que o código registra

Tipos em `plataforma/services/analytics.py`:

`page_view`, `view_home`, `view_plans`, `click_plan`, `click_subscribe`, `initiate_checkout`, `registration_start`, `registration_complete`, `portal_created`, `purchase`, `heartbeat`.

`registrar_evento` **ignora o evento se o host não for da plataforma**. Visita ao jornal do cliente não entra em `AnalyticsEvent`. O contador `Noticia.visualizacoes` é outro mecanismo, no detalhe da notícia, e não guarda origem nem dispositivo.

O painel `/master/analytics/` separa:

- funil grátis: clique em criar portal → `portal_created`
- funil pago: clique no plano → `initiate_checkout`
- comparação: visita a `/comece/`

`purchase` é contado à parte, com deduplicação por `kiwify_order_id`. Clique não vira compra. O funil pago exibido **não inclui** compra, retorno da Kiwify, fim do onboarding nem primeira notícia.

### O que o pedido pede e ainda não está no funil

| Etapa pedida | Situação no código |
|--------------|--------------------|
| Visita à página inicial | `view_home` existe, só no host da plataforma |
| Visualização dos planos | `view_plans` existe |
| Clique em contratar | `click_plan` / `click_subscribe` existem |
| Início efetivo do checkout | `initiate_checkout` ao abrir `/comece/<plano>/` |
| Retorno da Kiwify | Não há tipo próprio |
| Compra confirmada por webhook | `purchase` em `registrar_compra`, fora da fila sequencial do funil pago |
| Criação do portal | `portal_created` existe |
| Conclusão do onboarding | Não há evento de analytics |
| Primeira notícia publicada | Não há evento de analytics |

No SQLite local (não é produção) há 293 eventos e 14 sessões: `page_view` 128, `view_home` 102, `click_subscribe` 39, `view_plans` 10, `initiate_checkout` 8, `click_plan` 3, `registration_start` 3. Zero `purchase`, zero `portal_created`, zero `registration_complete`. Esses números **não** descrevem o funil real dos 56 portais.

O Master já mostra, por portal, quantidade de notícias e uso de armazenamento. Não mostra visitas do jornal, notícias mais lidas, origem, dispositivo nem atividade recente de leitura. Origem e dispositivo existem só para sessões do host comercial.

Há um aviso na suíte: paginação de `Portal` sem ordenação explícita no queryset anotado (`UnorderedObjectListWarning`). Não derrubou teste.

---

## 9. E-mail (Resend)

Envio em `plataforma/services/email.py`, POST HTTPS para `https://api.resend.com/emails`. A chave vem de `RESEND_API_KEY`. O remetente padrão é `DEFAULT_FROM_EMAIL` (`noreply@portalnoticias.com.br` se a variável faltar).

Comportamento já implementado e coberto por teste:

- Sem chave: status `nao_configurado`. Não marca como enviado.
- HTTP 4xx/5xx: status `falhou`, mensagem `Resend HTTP {status}: {detalhe}`.
- Segredos (`RESEND_API_KEY`, senha SMTP, webhook, `SECRET_KEY`, `DATABASE_URL`) são removidos do texto do erro e do log.
- Destinatário inválido: `falhou`, sem chamar a API.
- O painel Master conta `emails_falha` e a saúde operacional mostra o último erro, truncado.

Tipos: `onboarding`, `recuperacao_senha`, `teste_smtp`, `reenvio_acesso`, `notificacao_admin`.

**Os quatro erros citados no pedido não estão neste banco.** Diagnóstico possível só pelo código e pelo relato:

- A Resend, com domínio remetente não verificado, restringe o campo `to` à conta dona da API. A API responde 403 (`domain is not verified`) ou 422. Os testes simulam esses dois códigos e conferem que o log fica `falhou`.
- `diagnosticar_smtp(conectar=False)` só diz se a chave existe. Não valida domínio nem destinatário. Com `conectar=True`, um 401/403/404/405/422 ainda é tratado como “Resend alcançável”, então a saúde pode parecer ok mesmo com domínio não verificado.
- Sem `.env` e sem o `EmailLog` de produção, não dá para afirmar qual dos quatro registros é teste, domínio ou destinatário. Isso fica para a fase 5, lendo o banco de produção, sem imprimir a chave.

---

## 10. Kiwify, planos e monetização

Webhook: `plataforma/views_webhooks.py` + `services/kiwify.py` + `services/webhooks.py` + `services/onboarding.py`.

Autenticidade do webhook de produto/assinatura: query `signature`, fórmulas HMAC-SHA1 / SHA1 com `KIWIFY_WEBHOOK_SECRET`. Assinatura vazia é recusada. O segredo não entra em log.

Eventos tratados incluem compra aprovada/recusada/reembolsada, chargeback, PIX, boleto, carrinho abandonado, assinatura cancelada, atrasada e renovada. Cancelamento não apaga conteúdo. Bloqueio muda `Portal.status`.

Preços gravados pela migration `0009` e presentes no SQLite local:

| Código | Nome exibido | Preço no banco | Checkout / IDs Kiwify neste SQLite |
|--------|----------------|----------------|-------------------------------------|
| `inicial` | Inicial | 0,00 | vazios |
| `gratuito` | Gratuito | 0,00 | vazios |
| `basico` | Start | 29,90 | vazios |
| `profissional` | Pro | 49,90 | vazios |
| `premium` | Premium | 69,90 | vazios |

A página de venda mostra `Plano.preco_mensal`. O valor debitado é o do checkout da Kiwify, que vive em `checkout_url` e no painel da Kiwify. **Nesta máquina os links estão vazios, então a diferença site versus cobrança não foi medida.** A migration antiga cobrava 59,90 / 79,90 / 99,90 antes de `0009`. Não alterar preços nem assinaturas até comparar o banco de produção com os checkouts reais.

`ConfiguracaoMonetizacao` e `Portal.publicidade_modo` (`herdar`, `ativa`, `inativa`) já existem, com testes em `tests_monetizacao.py`. Limites `max_storage_mb`, `max_usuarios` e `max_noticias_mes` estão no plano e não bloqueiam as views.

Throttle de login e de ações sensíveis existe (`plataforma/security.py`). Não há fila de revisão para cadastro suspeito nem trava específica contra criação excessiva de portais, além da unicidade de e-mail/slug.

---

## 11. Ajuda

`/app/ajuda/` e `/master/atendimento/` já existem (`ConversaAjuda`, tipos dúvida/problema/sugestão, status aberta / aguardando cliente / aguardando suporte / encerrada). O checklist visual de primeiro acesso está em `plataforma/templates/plataforma/app/_progresso.html`. Não cobre “como receber notícias compartilhadas” nem o resumo do plano contratado como passo do guia.

---

## 12. Isolamento do cache da home

Corrigido no commit `8b0a0f2`, ainda nesta branch, sem migration e sem escrita no banco.

Havia duas classes `NoticiasBaseMixin` em `noticias/views.py`. A segunda, que era a efetiva, gravava `categorias_sidebar`, `noticias_populares` e `noticias_destaques_v2` sem `portal_id`. A classe duplicada foi removida. A que ficou usa `tenant:{portal_id}:{nome}` (`cache_key_portal`). A regra de notícia exclusiva (`is_staff`) não foi trocada.

Teste: `noticias/tests_cache_portal.py`, com dois portais, cache global antigo envenenado e home de um portal já aquecida. Categorias, populares e destaques de um não aparecem no outro.

---

## 13. Inventário do SQLite local

Não usar estes números como produção.

| Tabela | Quantidade |
|--------|------------|
| Portais | 1 (`portal-rondonia`, Ji-Paraná/RO, ativo, gratuito, setup concluído, 0 notícias) |
| Clientes | 1 |
| Usuários | 3 |
| Memberships | 1 |
| Assinaturas | 1 |
| Notícias | 0 |
| Categorias | 1 |
| Anúncios / contribuições | 0 |
| Webhooks | 0 |
| E-mails | 1 enviado, 0 falhas |
| Sessões / eventos de analytics | 14 / 293 |

Arquivos vazios não versionados na raiz do repo: `Aliases`, `git`, `python`. Não fazem parte da aplicação. Não foram apagados.

---

## 14. Testes executados

Comando: `py -3 manage.py test --verbosity 1`  
Diretório: `C:\sites\portal_noticias`  
Resultado: **Ran 332 tests in 82.746s — OK**  
Banco de teste criado e destruído pelo Django. `db.sqlite3` de desenvolvimento preservado (cópia em `C:\sites\backups\auditoria-rede-2026-10-12\`).

Módulos: `plataforma/tests.py`, `tests_adaptive_engine`, `tests_analytics`, `tests_monetizacao`, `tests_primeiro_acesso`, `tests_onboarding_fluxo`, `tests_ui`, `tests_urls_portal`, `tests_comercial`, `tests_ajuda`, `tests_onboarding_comecar`, `tests_onboarding_email`, `tests_seguranca`, `tests_pos_login`, `tests_isolamento`, `tests_onboarding_gate`, `tests_operacao`, `tests_pwa`, `tests_identidade`, `noticias/tests.py`.

Avisos que não falharam o teste:

- `UnorderedObjectListWarning` na paginação de `Portal`.
- Logs esperados de falha Resend 422/403 e de e-mail não configurado, gerados pelos próprios testes.

Nenhuma falha anterior ficou pendente nesta execução.

---

## 15. Lacunas em relação ao pedido

1. **Onboarding inteligente para cadastros novos:** cidade/estado já são pedidos no grátis, sem geolocalização, sem confirmação prévia e sem nome sugerido. O pago ainda não pede cidade nesse passo. Portais existentes não devem ser reescritos.
2. **Distribuição central:** ausente. Precisa de modelos novos, aditivos, sem sobrescrever `Noticia` local.
3. **Identidade independente:** já existe e deve permanecer.
4. **Métricas por portal do jornal:** ausentes no analytics. O funil comercial existe e está incompleto em relação à lista pedida.
5. **E-mails:** o código já não marca rejeição como envio. Os quatro erros de produção não estão acessíveis aqui.
6. **Guia do cliente:** checklist parcial existe. Falta o trecho de notícia compartilhada e de recursos do plano.
7. **Monetização:** política de anúncio existe. Conferência de preço real e preparação de inventário publicitário dependem dos dados de produção. Não prometer receita.
8. **Abuso:** throttle de login existe. Não há revisão antes de bloqueio de cadastro.

---

## 16. Plano técnico proposto (ainda não executado)

Nenhuma fase abaixo foi implementada. A regra é migration aditiva, feature flag ou fluxo só para portal novo, e reversão por rollback da migration mais checkout desta branch.

### Fase 1 — Auditoria

Concluída neste documento. Não alterou comportamento.

### Fase 2 — Cadastro e onboarding (só novos)

- Novo passo antes de `provisionar_portal_gratuito` e antes de concluir o setup pago: cidade, UF, confirmação, nome sugerido editável (`Notícias de {Cidade}`), slug editável.
- Geolocalização só no navegador, com permissão, como sugestão. Sem geolocalização, o formulário manual continua válido.
- Não rodar update em `Portal` com `setup_concluido=True` já existente.
- Estender o checklist atual em vez de criar um segundo sistema de progresso. Incluir “cidade confirmada” e, depois da fase 3, “notícias compartilhadas”.
- Testes novos ao lado de `tests_onboarding_fluxo` e `tests_primeiro_acesso`. Os 332 atuais têm de continuar passando.

### Fase 3 — Distribuição editorial

Modelos novos, sem alterar colunas obrigatórias de `Noticia`:

- `NoticiaCentral`: título, resumo, corpo, categoria sugerida, cidade, estado, região, data, origem, status editorial (`rascunho`, `revisada`, `distribuida`, `ocultada`).
- `DistribuicaoNoticia`: FK central, FK portal, status por destino (`pendente`, `publicada`, `falhou`, `ocultada`), FK opcional para a `Noticia` cópia, erro, unique `(central, portal)`.

Regras:

- Seleção por portal, cidade, estado, região ou todos os elegíveis (`status=ativo`).
- Cópia criada com `all_objects` no portal destino, categoria local resolvida ou criada sem mexer nas categorias já usadas.
- Falha de um destino não reverte os outros (`transaction.atomic` por portal).
- Republicar o mesmo par central+portal não duplica.
- Ocultar no Master marca a cópia como não pública ou remove só a cópia, nunca as notícias cujo `criado_por` é o cliente e que não têm FK de distribuição.
- Origem obrigatória no formulário. Sem importação automática de terceiros.
- Corrigir o `NoticiasBaseMixin` duplicado na mesma fase, com teste de isolamento de cache, antes de exibir notícia compartilhada.

### Fase 4 — Métricas e funil

- Eventos novos, idempotentes: `kiwify_return`, `purchase` já existente, `onboarding_complete`, `first_news`.
- Não contar `click_plan` como compra.
- Deduplicar por sessão + tipo + referência externa.
- Métricas do jornal (pageview, origem, dispositivo) só com portal resolvido, em tabela ou evento separado do funil comercial, para não misturar visita ao portal do cliente com visita à landing.
- O painel só soma o que estiver em `AnalyticsEvent` / contador de notícia. Sem número estimado.

### Fase 5 — E-mail e monetização

- Ler `EmailLog` de **produção** (somente leitura) e classificar os quatro erros sem gravar a API key.
- Ajustar a mensagem da saúde quando a Resend responder restrição de `to` ou domínio não verificado, apontando verificação do domínio remetente. Não marcar `enviado` nesse caso (já é o comportamento; reforçar com teste do corpo real da Resend, sem chamada de rede no teste).
- Relatório de preço exibido versus `checkout_url`, sem `save()` em `Plano` nem em `Assinatura`.
- Inventário de páginas elegíveis a anúncio a partir de tráfego real, sem ativar rede de anúncios sozinho.
- Sinalização de cadastro suspeito para revisão no Master. Bloqueio definitivo continua manual.

### Fase 6 — Homologação

- Testes novos + os 332 atuais.
- `migrate` em cópia do Postgres, nunca no SQLite local como se fosse produção.
- Dump anterior à migration de produção.
- Reversão: `migrate plataforma <anterior>` para migrations reversíveis; distribuição pode ser desligada por flag sem apagar `Noticia` local.
- Deploy só depois dessa prova.

---

## 17. Riscos restantes

- Trabalhar em cima do SQLite local apagaria a noção de “56 portais”, mas **não** tocaria a produção. O risco real é apontar `DATABASE_URL` de produção e rodar migrate, flush ou teste sem banco de teste isolado.
- O mixin de cache duplicado pode misturar listas de notícias entre portais em produção hoje. Correção pequena, porém é mudança de comportamento e fica para depois desta auditoria.
- Django local 5.1.6 versus requisito 5.2.4. A suíte passou em 5.1.6. Não atualizar o pacote no meio da evolução sem uma rodada de teste dedicada.
- Preços e os quatro e-mails seguem não verificados contra produção.

---

## 18. Reversão desta etapa

Esta etapa não tem migration nem alteração de código de aplicação. Para descartá-la:

```text
git checkout master
git branch -D evolucao/rede-nacional
```

O backup do SQLite local permanece em `C:\sites\backups\auditoria-rede-2026-10-12\db.sqlite3`.
