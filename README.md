# Gestão de Estágios: Fonoaudiologia UFCSPA

Sistema web para a **comissão de estágios do Curso de Fonoaudiologia da UFCSPA** planejar
e acompanhar a **escala de estágios** dos alunos ao longo do ciclo (ano letivo). Substitui o
controle em planilhas por um motor de escalonamento determinístico, com ajustes manuais
validados, trilha de auditoria e exportação.

**Versão atual: 1.0.0** ([histórico](CHANGELOG.md)). Esta versão foi adequada à **Nota
Técnica Nº 02/2026 da SETIC**.

---

## Situação: uso autorizado em ambiente controlado

A SETIC avaliou o sistema na **Nota Técnica Nº 02/2026**, de 20/10/2026, e autorizou a
disponibilização **em caráter excepcional e temporário**, nestas condições:

| Condição | Valor |
|---|---|
| Quem usa | **Uma usuária** da coordenação dos estágios, identificada nominalmente no termo de aceite (item 7.1.1) |
| Contas adicionais | **Proibidas**. Não há compartilhamento de credencial nem criação de novas contas (7.1.2). |
| Onde roda | **Só na rede interna da UFCSPA ou pela VPN**. Sem acesso público pela Internet (7.1.3 e 7.1.4). |
| Dados de saúde | **Proibidos**, em especial os de pacientes dos campos de estágio (7.2.2) |
| Vigência | **12 meses** a partir da implantação, com renovação mediante reavaliação (9.4) |
| Ampliação de uso | Novos usuários, perfis, cursos ou integrações (ex.: login institucional) **dependem de nova avaliação da SETIC** (7.1.5) |
| Manutenção | Fica com a **unidade demandante**. A SETIC só hospeda, faz backup e monitora a infraestrutura (seção 8). |

> A autorização **não** é homologação técnica, certificação de segurança nem incorporação ao
> portfólio de sistemas da SETIC.

O sistema **aplica essas condições por padrão**: em produção só entra perfil de coordenação,
só existe uma conta ativa, e as páginas não usam nenhum recurso externo. Ver
[Segurança](#segurança).

---

## Sumário

- [O que a SETIC exigiu e como foi atendido](#o-que-a-setic-exigiu-e-como-foi-atendido)
- [Início rápido (Docker)](#início-rápido-docker)
- [Desenvolvimento sem Docker](#desenvolvimento-sem-docker)
- [Configuração](#configuração)
- [Segurança](#segurança)
- [Dados pessoais (LGPD)](#dados-pessoais-lgpd)
- [Implantação e novas versões](#implantação-e-novas-versões)
- [Operação: scripts](#operação-scripts)
- [Testes](#testes)
- [O motor de escala](#o-motor-de-escala)
- [Estrutura do projeto](#estrutura-do-projeto)
- [Documentação](#documentação)
- [Responsáveis](#responsáveis)

---

## O que a SETIC exigiu e como foi atendido

O resumo está abaixo. A matriz completa, item a item e com o teste que comprova cada ponto,
está em **[`docs/CONFORMIDADE_SETIC.md`](docs/CONFORMIDADE_SETIC.md)**.

| Item da Nota | Exigência | Como o sistema atende |
|---|---|---|
| **7.1** Escopo | Uma usuária, sem contas extras, só rede interna | `PERFIS_PERMITIDOS` (padrão: só coordenação), conferido no login **e a cada requisição**. `MAX_USUARIOS_ATIVOS` = 1 em produção. O botão de login institucional (SSO) foi retirado. Fontes e scripts são servidos pelo próprio sistema, e a CSP bloqueia recurso externo. |
| **7.2** Dados pessoais | Inventário; proibição de dado de saúde; mínimo necessário | [Inventário de dados](docs/INVENTARIO_DADOS_PESSOAIS.md). Aviso de proibição e limite de 120 caracteres nos campos de texto livre. A restrição de local do aluno não guarda motivo. Rotina de retenção e anonimização. |
| **7.3** Entrega | Imagem de contêiner com tag imutável (sem `latest`); configuração por variáveis documentadas; sem credenciais na imagem ou no repositório; instruções de implantação | `Dockerfile` (Alpine, usuário sem privilégio, base fixada por digest). `docker/construir_imagem.sh` (recusa tag repetida). [Tabela de variáveis](docs/IMPLANTACAO.md#3-variáveis-de-ambiente). `.gitignore`/`.dockerignore`. Em produção, recusa subir com `SECRET_KEY` fraca. [Guia de implantação](docs/IMPLANTACAO.md). |
| **7.4** Segurança mínima | Log de acessos e de inclusão, alteração e exclusão, com usuário, data e hora | Tabela **`auditoria`**, preenchida **automaticamente** a cada mudança de dado (com o antes e o depois) e a cada login, falha, bloqueio ou logout. Um gatilho no banco impede alterar a trilha. Log de acesso em JSON no stdout. |
| **7.5** Verificação prévia | Sem vulnerabilidade crítica ou alta; chamado a cada versão | `pip-audit`: 0. **Trivy na imagem 1.0.0: 0 críticas e 0 altas** ([relatórios](docs/varreduras/)). Dependências travadas com hash. Modelo de chamado no [guia](docs/IMPLANTACAO.md#5-nova-versão-item-752) e seção por versão no [CHANGELOG](CHANGELOG.md). |
| **9.4** Desativação | Exportar e entregar os dados | `scripts/exportar_dados.py` gera um CSV por tabela, sem hash de senha. |

**Ainda dependem da unidade, fora do código:**
- termo de aceite no SEI (9.5);
- nomear os responsáveis institucional e técnico (8.1.2);
- ciência do Encarregado de dados sobre o inventário e definição dos prazos de retenção (7.2.1);
- repositório institucional com leitura para a SETIC (8.1.3).

---

## Início rápido (Docker)

Precisa só de **Docker** (no Windows, o Docker Desktop com WSL 2) e **Git**. Não é preciso
instalar Python nem PostgreSQL.

> 🪟 **No Windows**, siga o passo a passo completo em
> **[`docs/INSTALACAO_WINDOWS.md`](docs/INSTALACAO_WINDOWS.md)**.

```bash
# 1. Subir PostgreSQL + aplicação (as migrations rodam na subida)
docker compose -f docker/compose.local.yml up -d --build
docker compose -f docker/compose.local.yml ps          # esperar "(healthy)"

# 2. Catálogos iniciais (áreas, docentes, locais)
docker compose -f docker/compose.local.yml exec app python scripts/seed.py /seed/seed_v2.sql

# 3. Conta de acesso (a senha é pedida no terminal)
docker compose -f docker/compose.local.yml exec app python scripts/criar_usuario.py "Seu Nome" seu.email@ufcspa.edu.br coordenacao

# 4. Abrir http://localhost:8090   (outra porta: PORTA_LOCAL=9000 docker compose ...)

# 5. Testes, num banco separado e sem Python na máquina
docker compose -f docker/compose.local.yml --profile testes run --rm testes
```

**Os dados ficam no PostgreSQL.** No ambiente local, o banco fica no volume Docker
`estagios-local_dados_pg`:
- **sobrevive** a `down`, à reinicialização do PC e a novos builds;
- **é apagado** com `down -v`.

O ambiente local é **só para teste**: não tem backup e não deve receber dados reais de
alunos.

---

## Desenvolvimento sem Docker

Pré-requisitos: **Python 3.13** (a mesma versão da imagem) e um **PostgreSQL** acessível.

```bash
python3.13 -m venv .venv
source .venv/bin/activate                     # Windows: .venv\Scripts\Activate.ps1
pip install --require-hashes -r requirements.txt -r requirements-dev.txt

cp .env.example .env                          # preencher DATABASE_URL e SECRET_KEY
alembic upgrade head                          # migrations
python scripts/seed.py                        # catálogos a partir de docs/seed_v2.sql
python scripts/criar_usuario.py "Nome" email@ufcspa.edu.br coordenacao
uvicorn app.main:app --reload                 # http://localhost:8000
```

> ⚠️ **`scripts/seed.py` faz `TRUNCATE ... CASCADE`** nos catálogos, e o CASCADE em `ciclos`
> apaga alunos, matrículas e escala. Por isso ele **recusa** rodar num banco com alunos, a
> não ser com `--forcar`.

Para ver as telas de docente e aluno em dev, use
`PERFIS_PERMITIDOS=administrador,coordenacao,docente,aluno` no `.env`.

---

## Configuração

Tudo vem de **variáveis de ambiente** (em dev, do `.env`; o modelo é o `.env.example`).
Nenhuma credencial fica no código, na imagem ou no repositório. A tabela completa, com
finalidade, obrigatoriedade, formato, exemplo e padrão de cada variável, está em
**[`docs/IMPLANTACAO.md` §3](docs/IMPLANTACAO.md#3-variáveis-de-ambiente)**.

| Variável | Para quê | Padrão |
|---|---|---|
| `DATABASE_URL` | conexão com o PostgreSQL (**obrigatória**) | — |
| `SECRET_KEY` | assina o cookie de sessão (**obrigatória em prod**, ≥ 32 caracteres) | inseguro de dev, recusado em prod |
| `APP_ENV` | `dev` ou `prod` | `dev` (`prod` na imagem) |
| `PERFIS_PERMITIDOS` | perfis que podem entrar | `coordenacao,administrador` |
| `MAX_USUARIOS_ATIVOS` | teto de contas ativas | 1 em prod; sem teto em dev |
| `LOGIN_MAX_TENTATIVAS` / `LOGIN_JANELA_MINUTOS` | bloqueio por força bruta | 5 / 15 |
| `EXPOR_DOCS_API` | liga `/docs` e `/openapi.json` | só em dev |
| `LOG_LEVEL` / `LOG_FORMATO` | log em stdout | `INFO` / `json` |
| `FORWARDED_ALLOW_IPS` | IP do proxy reverso, para a auditoria gravar o IP real (imagem) | `127.0.0.1` |

---

## Segurança

### Acesso e perfis

O código tem quatro perfis (`app/models/enums.py::PerfilUsuario`) e **três alcances** de rota:

| Alcance | Rotas | `administrador`/`coordenacao` | `docente` | `aluno` |
|---|---|:--:|:--:|:--:|
| Escrita e operação | cadastros, bootstrap, geração, ajustes, remanejar, **toda a API JSON** | ✅ | ❌ | ❌ |
| Operação em leitura | `/ui/painel`, `/ui/historico` | ✅ | ✅ | ❌ |
| A escala | `/ui/estagios`, calendário do aluno, downloads | ✅ | ✅ | ✅ |

> **Pela Nota Técnica, só a coordenação entra.** `docente` e `aluno` ficam desligados por
> `PERFIS_PERMITIDOS`. Ligar esses perfis, ou implementar o login institucional (SSO,
> `docs/BACKLOG_ACESSO.md`, Fase B, **suspensa**), amplia o escopo e exige nova avaliação
> da SETIC.

A autorização é aplicada em três camadas:

1. **Gate de rota** (`app/routers/acesso.py`): `exigir_sessao`, `exigir_coordenacao` e
   `exigir_leitura_ampla`, declarados no router de cada módulo. É a proteção real.
2. **Rede de segurança** (middleware em `main.py`): perfil de leitura não executa método de
   escrita em rota nenhuma.
3. **Cortesia na tela** (`menu_de()` e `pode_editar`): só esconde o que a rota já recusa.

`tests/test_autorizacao.py` varre todas as rotas e falha se alguma nascer sem gate.

### Proteções

- **Senha** com hash bcrypt. **Sessão** em JWT (PyJWT, HS256) no cookie `HttpOnly`,
  `SameSite=Lax` e `Secure` em produção, com validade de `SESSAO_HORAS` e `exp`/`iat`
  obrigatórios.
- **Bloqueio de força bruta:** 5 falhas para o mesmo e-mail em 15 minutos bloqueiam o
  login, até com a senha certa. A mensagem de erro é sempre a mesma, para não revelar quais
  e-mails existem.
- **Cabeçalhos:**
  - `Content-Security-Policy`, só com `'self'`;
  - `X-Frame-Options: DENY`;
  - `X-Content-Type-Options: nosniff`;
  - `Referrer-Policy`;
  - `Permissions-Policy`;
  - `Strict-Transport-Security` em produção;
  - `Cache-Control: no-store` nas telas.
- **Superfície mínima:**
  - logout por POST;
  - `/docs` desligado em produção;
  - `/health` não expõe o ambiente;
  - htmx sem `eval`;
  - nenhum recurso externo nas páginas.
- **Contêiner:**
  - base Alpine fixada por digest;
  - usuário sem privilégio (uid 10001);
  - funciona com `--read-only`;
  - sem `pip`/`setuptools` na imagem final;
  - dependências instaladas com `--require-hashes`.

### Auditoria e logs (item 7.4)

- **Tabela `auditoria`**, no banco e portanto no backup. Cada linha tem `quando` (data e
  hora com fuso), `usuario_id`, `usuario_email`, `acao`, `entidade`, `registro_id`, `dados`,
  `ip` e `rota`.
  - **Automática** (`app/core/auditoria.py`): toda inclusão (valores), alteração (antes →
    depois) e exclusão (o que existia) feita pelo ORM é registrada na **mesma transação**.
    Operações em lote registram os ids afetados. Código novo não precisa fazer nada para ser
    auditado.
  - **Acessos:** `login`, `login_falha` (com o motivo), `login_bloqueado` e `logout`.
  - **Scripts:** registram com `rota = script:<nome>` e o usuário do sistema operacional.
  - **Integridade:** um gatilho no banco impede `UPDATE` na trilha. O hash de senha nunca é
    gravado.
  - SQL bruto (`text()`, `exec_driver_sql`) escapa dos eventos e precisa chamar
    `auditoria.registrar(...)`.
- **stdout:** uma linha JSON por requisição (usuário, IP, método, caminho, status e duração),
  para o coletor de logs da SETIC.

Consulta rápida:
```sql
SELECT quando, usuario_email, acao, entidade, registro_id, ip, rota
FROM auditoria ORDER BY id DESC LIMIT 50;
```

---

## Dados pessoais (LGPD)

- **Inventário** dos dados tratados (tabela, campo, titular, finalidade, necessidade e
  retenção) em **[`docs/INVENTARIO_DADOS_PESSOAIS.md`](docs/INVENTARIO_DADOS_PESSOAIS.md)**.
  É um rascunho: a unidade define os prazos e o Encarregado de dados precisa ter ciência.
- **Dado de saúde é proibido** (item 7.2.2). Os campos de texto livre ("motivo" de
  afastamento, de indisponibilidade e de interrupção) mostram um aviso e aceitam até 120
  caracteres. A restrição de local de um aluno registra **só** o local, nunca o motivo.
- **O sistema não coleta** CPF, RG, endereço, telefone, data de nascimento nem dado de
  paciente.
- **Retenção:** `scripts/retencao.py` anonimiza alunos e histórico de ciclos antigos e
  expurga a auditoria vencida. Roda em simulação por padrão.
- **Exportação:** `scripts/exportar_dados.py`, para a desativação (item 9.4).

---

## Implantação e novas versões

O guia de implantação para a SETIC está em **[`docs/IMPLANTACAO.md`](docs/IMPLANTACAO.md)**.
Ele cobre requisitos, portas, volumes, banco, variáveis, primeira implantação, atualização,
backup e desativação.

**Imagem:**
- `gestao-estagios-fono:<versão>`, sempre com tag imutável e **nunca `latest`**;
- linux/amd64, ~178 MB;
- porta 8000;
- sem volumes: todo o estado fica no PostgreSQL.

**Fluxo de nova versão (item 7.5.2):**

1. Subir `__version__` em `app/__init__.py` e escrever a seção da versão no `CHANGELOG.md`.
2. `pip-compile --generate-hashes --strip-extras --allow-unsafe requirements.in` e depois
   `pip-audit -r requirements.txt --require-hashes`. O resultado precisa ser zero.
3. Rodar os testes (`pytest` ou o perfil `testes` do compose).
4. Construir com `docker/construir_imagem.sh`, que gera amd64 e recusa tag repetida ou
   versão sem CHANGELOG.
5. Varrer com Trivy: zero críticas e zero altas. Salvar o relatório em `docs/varreduras/`.
6. Publicar no registro indicado pela SETIC e **abrir o chamado** (modelo no guia, §5).

**Prazos da Nota (9.2), contados da notificação da SETIC:** vulnerabilidade **crítica em até
7 dias** e **alta em até 30 dias**.

---

## Operação: scripts

Os scripts rodam com `python scripts/<nome>.py`. No contêiner, use
`docker compose ... exec app python scripts/<nome>.py` ou
`docker run --rm --env-file prod.env <imagem> python scripts/<nome>.py`.

| Script | Uso |
|---|---|
| `criar_usuario.py "Nome" email perfil` | cria a conta, ou troca a senha se o e-mail já existe. A senha é pedida no terminal. |
| `desativar_usuario.py email` | desativa a conta. Para trocar a usuária: desativar, criar a nova e fazer novo aceite no SEI. |
| `seed.py [arquivo.sql] [--forcar]` | carrega os catálogos. Recusa banco com alunos sem `--forcar`. |
| `exportar_dados.py destino.zip` | exporta todas as tabelas em CSV (desativação, item 9.4) |
| `retencao.py --anos-ciclos N --anos-auditoria M [--aplicar]` | anonimização e expurgo por prazo |
| `diagnostico_caixas.py` | lista locais ativos que não geram nenhum grupo no ciclo |

---

## Testes

```bash
pytest                                        # tudo
pytest tests/test_conformidade.py -v          # as exigências da Nota Técnica (20 testes)
pytest tests/test_motor_escala.py::test_nome -x
docker compose -f docker/compose.local.yml --profile testes run --rm testes   # sem Python local
```

- Os testes usam um **PostgreSQL real**, com migrations e seed aplicados. Cada teste roda numa
  transação revertida, então nada persiste.
- **`tests/test_conformidade.py`** tem um teste para cada exigência da Nota verificável em
  código. **Esses testes precisam passar sempre.**
- **Situação atual:** ~320 passam. Há 11 ou 12 falhas **antigas, herdadas da v2**, não
  ligadas à adequação. Elas ficam em `test_reflow_pendencias.py` (8), `test_ajustes_ui`,
  `test_alunos`, `test_motor_eventos` e `test_bootstrap_oferta`. Ver `CLAUDE.md`.

---

## O motor de escala

Fica em `app/services/motor/` e é o coração do sistema. A **especificação autoritativa é
[`docs/REGRAS_MOTOR_ESCALA.md`](docs/REGRAS_MOTOR_ESCALA.md)**, citada por seção (ex.:
§5.3). Leia antes de mexer no motor.

**Ideia central, _grade-primeiro_:** primeiro o sistema materializa o *molde* inteiro, com
todos os grupos possíveis ("caixas") de todos os locais, já com datas reais. Só depois
preenche com alunos. As datas dependem **apenas** da infraestrutura: calendário, afastamentos
e número de encontros. Trocar quem está na fila muda o conteúdo das caixas, nunca as caixas.

**Pipeline** (`motor/escala.py::gerar_escala`):

1. **`molde.py`** (puro, sem banco): fatia as datas viáveis em blocos de N encontros. Cada
   bloco completo vira uma `Caixa`; o bloco final incompleto é descartado (§8.1).
2. **`preenchimento.py`**: preenche o molde priorizando, nesta ordem, a **cobertura** (mais
   alunos concluindo as áreas) e a **ocupação**. Resolve primeiro as áreas mais restritas
   (§5.3). Quem não coube vai para a fila com a **causa**: conflito, capacidade ou falta de
   grupo.
3. **`consolidacao.py`**: "sempre tentar fechar" (§6). Move alunos de caixas fracas para
   caixas quase cheias sem perder cobertura.

**Apoio:**
- **`restricoes.py`**: restrições de carga invioláveis (§3), que valem também no ajuste
  manual:
  - sem sobreposição de horário;
  - **1h30** de intervalo mínimo entre áreas no mesmo dia;
  - **30 h** semanais no máximo (pico);
  - locais bloqueados para o aluno.
- **`ajuste.py`**: ajuste manual (§9). Valida antes de aplicar e recusa explicando o motivo.
  A colocação manual nasce **fixada**.
- **`montagem.py`**: pré-montagem manual dos alunos prioritários (cada colocação é um *pin*).
- **`estado.py`**, **`calendario.py`**, **`encontros.py`**, **`eventos_ciclo.py`**,
  **`persistencia.py`**: ponte com o banco, datas, sessões e eventos de meio de ciclo (§10).

**Conceitos do domínio:**
- **Ciclo** = um ano letivo (`rascunho` → `em_andamento` → `encerrado`).
- **Slot** = 1 local = campo + dia + turno.
- **FaseArea:** `_7` (7º semestre, Audiologia I) e `_9_10` (9º e 10º).
- **`incompleta`** = carga não concluída no período, que passa para o próximo ciclo (§10.5).

---

## Estrutura do projeto

```
app/
├── __init__.py          # __version__ — a mesma da tag da imagem
├── main.py              # montagem: routers, middlewares (auditoria, log, cabeçalhos), handlers
├── core/
│   ├── config.py        # variáveis de ambiente + validação de produção
│   ├── auditoria.py     # trilha automática (eventos do SQLAlchemy) — item 7.4
│   ├── logs.py          # log JSON em stdout
│   ├── seguranca.py     # senha (bcrypt) e sessão (PyJWT)
│   └── ...              # database, templates, rótulos, navegação, passos
├── models/              # SQLAlchemy (enums.py = CREATE TYPE do Postgres; auditoria.py)
├── schemas/             # Pydantic
├── services/            # regras de negócio (independentes do FastAPI)
│   └── motor/           # motor de escala
├── routers/             # API JSON (só coordenação) + ui/ (páginas e parciais HTMX)
├── templates/           # Jinja2
└── static/              # CSS, JS (htmx), imagens e fontes (Inter, servida localmente)

alembic/                 # migrations (a última cria a tabela auditoria)
docker/
├── entrypoint.sh        # sobe o uvicorn ou executa um comando
├── construir_imagem.sh  # build com tag da versão (amd64)
├── compose.local.yml    # PostgreSQL + app + perfil de testes, para validação local
└── rodar_testes.sh      # suíte dentro do Docker
docs/                    # ver "Documentação" abaixo
scripts/                 # seed, contas, exportação, retenção, diagnóstico
tests/                   # pytest (inclui test_conformidade.py)
Dockerfile               # imagem de produção (Alpine, multi-estágio)
requirements.in          # dependências diretas → requirements.txt (gerado, com hashes)
CHANGELOG.md             # uma seção por versão = texto do chamado à SETIC
```

---

## Documentação

| Documento | Conteúdo |
|---|---|
| [`docs/CONFORMIDADE_SETIC.md`](docs/CONFORMIDADE_SETIC.md) | Cada item da Nota Técnica: como foi atendido, onde está e qual teste comprova; pendências e backlog |
| [`docs/IMPLANTACAO.md`](docs/IMPLANTACAO.md) | Guia para a SETIC: requisitos, variáveis, implantação, nova versão, operação, backup, desativação |
| [`docs/INSTALACAO_WINDOWS.md`](docs/INSTALACAO_WINDOWS.md) | Passo a passo no Windows, do clone ao teste |
| [`docs/INVENTARIO_DADOS_PESSOAIS.md`](docs/INVENTARIO_DADOS_PESSOAIS.md) | Inventário LGPD (rascunho para validação) |
| [`docs/varreduras/`](docs/varreduras/) | Relatórios de vulnerabilidade de cada versão (Trivy e pip-audit) |
| [`CHANGELOG.md`](CHANGELOG.md) | Histórico de versões |
| [`docs/REGRAS_MOTOR_ESCALA.md`](docs/REGRAS_MOTOR_ESCALA.md) | Especificação do motor de escala |
| `docs/modelagem_dados/` | Esquema do banco (SQL, DBML e documentação) |
| `docs/seed_v2.sql` | Catálogos iniciais (contém nomes e e-mails de docentes: **não publicar em repositório público**) |
| `CLAUDE.md` | Guia técnico para quem mantém o código |

---

## Responsáveis

Exigido pela Nota Técnica, item 8.1.2. Manter atualizado e comunicar mudanças à SETIC.

| Papel | Nome | Contato |
|---|---|---|
| Responsável institucional (servidor do quadro permanente) | _a preencher_ | _a preencher_ |
| Responsável técnico pelo desenvolvimento | _a preencher_ | _a preencher_ |
| Usuária autorizada (item 7.1.1) | _a preencher_ | _a preencher_ |
| Processo SEI do aceite (item 9.5) | _a preencher_ | — |

**Incidentes de segurança** (suspeita de acesso indevido ou vazamento): comunicar
**imediatamente** à SETIC (item 9.1). A trilha `auditoria` e o log de acesso servem de base
para a apuração.

---

## Idioma

Domínio, comentários, identificadores, interface e mensagens de erro são em **português
(pt-BR)**.
