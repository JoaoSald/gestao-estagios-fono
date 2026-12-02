# Guia de implantação

**Sistema de Gestão de Estágios — Fonoaudiologia UFCSPA**

Documento de entrega à SETIC, conforme o item 7.3.4 da Nota Técnica Nº 02/2026: instruções
de implantação, portas, volumes, banco de dados, serviços externos e recursos
computacionais.

| | |
|---|---|
| Versão da aplicação | ver `app/__init__.py` e `CHANGELOG.md` |
| Imagem | `gestao-estagios-fono:<versão>` (tag imutável; **nunca** `latest`) |
| Responsável institucional | _preencher: nome, SIAPE, e-mail_ |
| Responsável técnico | _preencher: nome, vínculo, e-mail_ |
| Usuária autorizada (item 7.1.1) | _preencher: nome, e-mail institucional_ |
| Processo SEI do aceite (item 9.5) | _preencher_ |

---

## 1. Visão geral

```
navegador (rede interna / VPN)
        │  HTTPS
        ▼
proxy reverso da SETIC  ──►  contêiner da aplicação (porta 8000, HTTP)  ──►  PostgreSQL
```

- A aplicação é **sem estado**: não grava arquivos em disco. Todo o estado fica no PostgreSQL.
- A TLS termina no proxy reverso da SETIC. A aplicação marca o cookie de sessão como
  `Secure` (`APP_ENV=prod`) e envia `Strict-Transport-Security`.
- **Não há serviço externo.** Nenhuma chamada à internet: fontes e scripts são servidos
  pela própria aplicação, e os feriados vêm de uma biblioteca local (`holidays`).

## 2. Requisitos

| Item | Valor |
|---|---|
| Porta do contêiner | `8000/tcp` (HTTP), configurável por `PORTA` |
| Banco | PostgreSQL **14 ou superior** (desenvolvido e testado no 18), em base própria (ex.: `estagios_fono`) |
| Usuário do banco | dono da base (precisa criar tabelas, tipos ENUM e gatilho nas migrations) |
| Volumes persistentes | **nenhum** na aplicação. O backup é o do banco (item 8.2.3). |
| CPU | 1 vCPU é suficiente. A geração da escala usa ~100% de um núcleo por 1 a 30 s, sob demanda. |
| Memória | ~160 MB medidos em repouso com 2 workers (`docker stats`, 2026-12-02). Limite recomendado: 512 MB. |
| Disco | imagem de 178 MB (base `python:3.13-alpine3.22`, **linux/amd64**). Banco: estimativa < 200 MB por ano; a trilha de auditoria é o que mais cresce. |
| Arquitetura | `linux/amd64` (padrão do `docker/construir_imagem.sh`). Para ARM: `PLATAFORMA=linux/arm64`. |
| Usuários | 1 (escopo autorizado). Até ~5 simultâneos sem ajuste. |

## 3. Variáveis de ambiente

Atende ao item 7.3.2. Nenhuma credencial vai para a imagem ou para o repositório (item 7.3.3):
**todas são preenchidas no momento da implantação.**

| Variável | Finalidade | Obrigatória | Formato | Exemplo | Padrão |
|---|---|---|---|---|---|
| `DATABASE_URL` | Conexão com o PostgreSQL | **Sim** | URL SQLAlchemy `postgresql+psycopg2://usuário:senha@host:porta/base` | `postgresql+psycopg2://estagios:***@pg.interno:5432/estagios_fono` | — (sem ela, a aplicação não sobe) |
| `SECRET_KEY` | Assina o cookie de sessão (JWT HS256). Trocar derruba todas as sessões. | **Sim** em `prod` | texto aleatório, ≥ 32 caracteres | saída de `python -c "import secrets; print(secrets.token_urlsafe(48))"` | inseguro de dev; recusado em `prod` |
| `APP_ENV` | Ambiente | Não | `dev` \| `prod` | `prod` | `prod` na imagem; `dev` fora dela |
| `SESSAO_HORAS` | Validade da sessão ("manter conectado") | Não | inteiro (horas) | `12` | `12` |
| `PERFIS_PERMITIDOS` | Perfis que podem entrar (item 7.1) | Não | lista separada por vírgula entre `administrador`, `coordenacao`, `docente`, `aluno` | `coordenacao` | `coordenacao,administrador` |
| `MAX_USUARIOS_ATIVOS` | Teto de contas ativas (itens 7.1.1 e 7.1.2) | Não | inteiro; `0` = sem teto | `1` | `1` em `prod`; sem teto em `dev` |
| `LOGIN_MAX_TENTATIVAS` | Falhas de login antes do bloqueio | Não | inteiro ≥ 1 | `5` | `5` |
| `LOGIN_JANELA_MINUTOS` | Janela e duração do bloqueio | Não | inteiro ≥ 1 | `15` | `15` |
| `EXPOR_DOCS_API` | Liga `/docs`, `/redoc` e `/openapi.json` | Não | `true` \| `false` | `false` | `false` em `prod`; `true` em `dev` |
| `LOG_LEVEL` | Nível do log em stdout | Não | `DEBUG` \| `INFO` \| `WARNING` \| `ERROR` | `INFO` | `INFO` |
| `LOG_FORMATO` | Formato do log em stdout | Não | `json` \| `texto` | `json` | `json` |
| `PORTA` | Porta HTTP dentro do contêiner (entrypoint) | Não | inteiro | `8000` | `8000` |
| `WEB_CONCURRENCY` | Processos uvicorn (entrypoint) | Não | inteiro ≥ 1 | `2` | `2` |
| `FORWARDED_ALLOW_IPS` | IPs do proxy reverso confiáveis para `X-Forwarded-For`. Sem isso, a auditoria registra o IP do proxy e não o da usuária. (entrypoint) | **Recomendada** | IPs/redes separados por vírgula | `10.0.0.10` | `127.0.0.1` |
| `MIGRAR_NA_SUBIDA` | Roda `alembic upgrade head` antes de subir (entrypoint) | Não | `0` \| `1` | `0` | `0` |

## 4. Primeira implantação

```bash
IMG=registro.indicado.pela.setic/gestao-estagios-fono:1.0.0

# 1. Banco: criar a base e o usuário dono (feito pela SETIC).

# 2. Estrutura do banco (migrations)
docker run --rm --env-file prod.env $IMG alembic upgrade head

# 3. Catálogos iniciais (áreas, docentes, locais). O arquivo de seed NÃO está na imagem:
#    o responsável técnico o entrega à parte, e ele é montado só para este comando.
docker run --rm --env-file prod.env -v /caminho/seed_v2.sql:/seed.sql:ro $IMG \
    python scripts/seed.py /seed.sql

# 4. Conta da usuária autorizada (a senha é pedida no terminal)
docker run --rm -it --env-file prod.env $IMG \
    python scripts/criar_usuario.py "Nome da Usuária" usuaria@ufcspa.edu.br coordenacao

# 5. Subir
docker run -d --name estagios --restart unless-stopped \
    --env-file prod.env -p 8000:8000 --read-only --tmpfs /tmp \
    --memory 512m --cpus 1 $IMG
```

- O contêiner roda com usuário sem privilégio (uid 10001) e funciona com `--read-only`.
- `HEALTHCHECK` embutido: `GET /health` responde 200 com `{"status":"ok","db":"ok"}`, ou 503
  se o banco não responder.
- Para validar localmente antes do chamado: `docker compose -f docker/compose.local.yml up --build`, em
  http://localhost:8090 (outra porta: `PORTA_LOCAL=9000`).

## 5. Nova versão (item 7.5.2)

**Equipe de desenvolvimento:**

1. Subir a versão em `app/__init__.py` e escrever a seção no `CHANGELOG.md`.
2. Atualizar e varrer as dependências:
   ```bash
   pip-compile --generate-hashes --strip-extras --allow-unsafe requirements.in
   pip-audit -r requirements.txt --require-hashes          # zero críticas/altas
   pytest
   ```
3. Construir: `docker/construir_imagem.sh`. O script recusa tag repetida e versão sem
   CHANGELOG.
4. Varrer a imagem e guardar os relatórios em `docs/varreduras/<versão>-*.txt` para anexar ao
   chamado:
   ```bash
   docker run --rm -v /var/run/docker.sock:/var/run/docker.sock aquasec/trivy:0.58.1 \
       image --scanners vuln --severity CRITICAL,HIGH gestao-estagios-fono:<versão>
   ```
5. Publicar no registro indicado pela SETIC e abrir o chamado:

> **Assunto:** Atualização — Sistema de Estágios da Fonoaudiologia — versão X.Y.Z
>
> - **Imagem:** `registro/gestao-estagios-fono:X.Y.Z`
> - **Resumo das alterações:** _(copiar a seção da versão no CHANGELOG.md)_
> - **Variáveis de ambiente:** _novas / alteradas / removidas, ou "sem mudança"_
> - **Volumes:** _sem mudança_
> - **Estrutura de dados:** _migration(s) nova(s): sim/não, com o identificador_
> - **Varredura:** pip-audit e trivy sem vulnerabilidades críticas/altas (relatórios anexos)

**SETIC:**

```bash
# backup do banco antes de qualquer migration
docker run --rm --env-file prod.env $IMG_NOVA alembic upgrade head
docker rm -f estagios && docker run -d --name estagios ... $IMG_NOVA     # mesmos parâmetros
```

Para voltar à versão anterior: subir a tag antiga. Se houve migration, rode antes
`alembic downgrade <revisão anterior>` **com a imagem nova**, ou restaure o backup.

## 6. Operação

| Tarefa | Comando (`docker exec -it estagios ...` ou `docker run --rm --env-file prod.env $IMG ...`) |
|---|---|
| Trocar senha da usuária | `python scripts/criar_usuario.py "Nome" email coordenacao` (o mesmo e-mail atualiza a conta) |
| Trocar a usuária autorizada | `python scripts/desativar_usuario.py email_antigo` → `criar_usuario.py` com a nova → novo aceite no SEI |
| Expulsar todas as sessões | trocar `SECRET_KEY` e reiniciar |
| Exportar todos os dados (item 9.4) | `python scripts/exportar_dados.py /saida/estagios.zip` (montar `/saida` como volume) |
| Aplicar retenção (item 7.2) | `python scripts/retencao.py --anos-ciclos N --anos-auditoria M` simula; acrescente `--aplicar` para gravar |

### Logs e auditoria (item 7.4)

- **stdout:** uma linha JSON por requisição (`"evento": "acesso"`, com usuário, IP, método,
  caminho, status e duração) e uma por evento de auditoria. A coleta e a retenção ficam com a
  infraestrutura da SETIC.
- **Tabela `auditoria`:** fica no banco, portanto vai no backup. Consulta típica:
  ```sql
  SELECT quando, usuario_email, acao, entidade, registro_id, ip, rota, dados
  FROM auditoria ORDER BY quando DESC LIMIT 100;
  ```
  A tabela aceita inclusão e exclusão (expurgo por retenção), mas nunca alteração: um gatilho
  no banco impede `UPDATE`.

### Backup e restauração (item 8.2.3)

O único dado persistente é a base PostgreSQL, coberta pela rotina institucional de backup.
A conferência da integridade dos dados restaurados cabe à unidade demandante (item 8.3). O
roteiro sugerido para essa conferência é:

1. Subir a imagem apontando para a base restaurada.
2. Entrar com a conta autorizada.
3. Conferir no Painel o ciclo ativo e a contagem de alunos.
4. Conferir que `GET /health` responde `db: ok`.

## 7. Desativação (item 9.4)

1. `python scripts/exportar_dados.py /saida/estagios_<data>.zip` gera um CSV por tabela, sem
   hash de senha.
2. Entregar o arquivo à unidade demandante por meio institucional. O arquivo contém dados
   pessoais.
3. Remover o contêiner, a imagem e a base.
