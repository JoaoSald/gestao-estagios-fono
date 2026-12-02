# Conformidade com a Nota Técnica Nº 02/2026 — SETIC

Este documento cruza cada condição da Nota com o que a versão 1.0.0 implementa, e com o
teste que garante cada ponto. Os testes ficam em `tests/test_conformidade.py`, salvo
indicação.

**Legenda:**
- ✅ atendido no código
- 📄 atendido por documento
- 🏛️ ação da unidade ou da SETIC, fora do código
- ⚠️ atendido com limitação conhecida

## 7.1 Escopo de utilização

| Item | Situação | Como |
|---|---|---|
| 7.1.1 Uso restrito à usuária autorizada | ✅ 🏛️ | `PERFIS_PERMITIDOS` vale `coordenacao,administrador` por padrão. Docente e aluno não entram. O perfil é conferido no login **e a cada requisição** (`ler_token`), então mudar a variável vale na hora. Testes: `test_perfil_fora_do_escopo_nao_entra`, `test_cookie_de_perfil_fora_do_escopo_deixa_de_valer`. A identificação nominal fica no termo de aceite (🏛️). |
| 7.1.2 Sem contas adicionais | ✅ | `MAX_USUARIOS_ATIVOS` vale 1 em produção. `usuario.criar` recusa a segunda conta ativa. Teste: `test_teto_de_contas_ativas`, `test_padrao_de_producao_e_uma_conta_so_de_coordenacao`. |
| 7.1.3 Só rede interna ou VPN | ✅ 🏛️ | Nenhum recurso externo: a fonte vem de `/static/fonts`, sem Google Fonts. A CSP só permite `'self'`. Teste: `test_nenhum_recurso_externo_nas_paginas`. A restrição de rede é da infraestrutura (🏛️). |
| 7.1.4 Sem acesso público | 🏛️ | Infraestrutura. Em reforço, `/docs` e `/openapi.json` ficam desligados em produção. |
| 7.1.5 Ampliação passa pela SETIC | ✅ | O botão de SSO foi retirado (`login.html`), e a Fase B do `docs/BACKLOG_ACESSO.md` está **suspensa**. Liberar perfis exige mudar variável e reavaliar. |
| 7.1.6 | — | Declaratório. |

## 7.2 Proteção de dados pessoais

| Item | Situação | Como |
|---|---|---|
| 7.2.1 Inventário (finalidade, base legal, retenção) | 📄 🏛️ | Rascunho em `docs/INVENTARIO_DADOS_PESSOAIS.md`, levantado das tabelas reais. Falta a unidade decidir os prazos e dar ciência ao Encarregado. |
| 7.2.2 Vedado dado sensível ou de saúde | ✅ ⚠️ | Aviso em todos os campos de texto livre sobre pessoas (`ui.AVISO_DADO_SENSIVEL`). Motivo limitado a 120 caracteres no schema (afastamento, indisponibilidade, interrupção). A restrição de local do aluno **não guarda motivo**. Limitação: texto livre não pode ser filtrado automaticamente, então o cumprimento depende da usuária. |
| 7.2.3 Mínimo necessário | ✅ 📄 | O inventário avalia campo a campo. `alunos.email` foi marcado como dispensável. A exportação omite o hash de senha. |
| 7.2.4 Responsabilidade da unidade | 🏛️ | — |
| Retenção (prazos do inventário) | ✅ | `scripts/retencao.py` anonimiza ciclos antigos e expurga a auditoria. Roda em simulação por padrão. |

## 7.3 Requisitos de entrega

| Item | Situação | Como |
|---|---|---|
| 7.3.1 Imagem pronta, tag imutável, sem `latest` | ✅ | `Dockerfile` multi-estágio, com base fixada por digest. Validado de ponta a ponta no compose local e em execução `--read-only`. `docker/construir_imagem.sh` tira a tag de `app/__init__.py` e recusa tag repetida ou versão sem CHANGELOG. |
| 7.3.2 Configuração por variáveis documentadas | ✅ 📄 | Tabela completa em `docs/IMPLANTACAO.md` §3 (nome, finalidade, obrigatoriedade, formato, exemplo, padrão). `APP_ENV` só aceita `dev` ou `prod`. Teste: `test_app_env_so_aceita_valores_conhecidos`. |
| 7.3.3 Sem credenciais na imagem ou no repositório | ✅ 🏛️ | `.dockerignore` deixa fora `.env`, `docs/`, `tests/`, `*.sql`, `*.zip` e `*.docx`. O `.gitignore` cobre `.env`, `contas*.txt`, `teste*.txt` e `dados_*`. Em produção a aplicação **não sobe** com `SECRET_KEY` fraca. Teste: `test_producao_recusa_secret_key_fraca`. **Pendência 🏛️:** limpar os arquivos com senha e dado real que estão **fora** desta pasta (ver §Pendências). |
| 7.3.4 Instruções, portas, volumes, banco, serviços, recursos | 📄 | `docs/IMPLANTACAO.md`. |

## 7.4 Requisitos mínimos de segurança

| Item | Situação | Como |
|---|---|---|
| 7.4.1 Log de acessos e de inclusão, alteração e exclusão, com usuário, data e hora | ✅ | **Operações:** os eventos `after_flush` e `do_orm_execute` do SQLAlchemy (`app/core/auditoria.py`) gravam na tabela `auditoria`, na mesma transação, cada inclusão (valores), alteração (antes → depois) e exclusão (o que existia), inclusive as feitas em lote. Não depende de cada rota "lembrar". **Acessos:** login, falha (com motivo), bloqueio e logout vão para `auditoria`, e cada requisição gera uma linha JSON em stdout. O gatilho no banco impede alterar a trilha. Testes: `test_inclusao_alteracao_e_exclusao_saem_na_trilha_com_usuario`, `test_exclusao_em_lote_registra_ids_afetados`, `test_login_logout_e_falha_registrados`, `test_linha_de_auditoria_nao_pode_ser_alterada`, `test_script_identificado_na_trilha`, `test_senha_nunca_vai_para_a_trilha`. |

## 7.5 Verificação prévia e atualizações

| Item | Situação | Como |
|---|---|---|
| 7.5.1 Sem vulnerabilidade crítica ou alta | ✅ ⚠️ | As dependências estão travadas com hash e `pip-audit` não aponta **nenhuma vulnerabilidade** (2026-12-02). `python-jose` foi trocado por PyJWT. Ficaram fora da imagem: `httpx`, `watchfiles` e `websockets`. Endurecimentos: bloqueio por força bruta (`test_bloqueio_por_forca_bruta`), CSP e cabeçalhos (`test_cabecalhos_de_seguranca`), logout por POST (`test_logout_por_get_nao_existe_mais`), `/health` sem dado de ambiente, htmx sem `eval`, usuário sem privilégio no contêiner e `apk upgrade` na imagem. **Trivy na imagem `1.0.0` (linux/amd64): 0 críticas e 0 altas** (`docs/varreduras/1.0.0-trivy.txt`). Para chegar a isso, a base trocou de Debian slim, que tinha 53 altas sem correção publicada, para Alpine. Também saíram da imagem `pip` e `setuptools`, que traziam `urllib3` e `msgpack` vulneráveis. A suíte de testes passa na imagem Alpine. Limitação: a CSP mantém `'unsafe-inline'` em script e style, porque os templates têm JS inline (ver backlog). |
| 7.5.2 Chamado com tag, resumo, variáveis, volumes e dados | 📄 | `CHANGELOG.md` (uma seção por versão, nesse formato) e o modelo de chamado em `docs/IMPLANTACAO.md` §5. |

## 8, 9 Responsabilidades, incidentes, vigência

| Item | Situação | Como |
|---|---|---|
| 8.1.2 Responsáveis institucional e técnico | 🏛️ 📄 | Campos a preencher no cabeçalho de `docs/IMPLANTACAO.md`. |
| 8.1.3 Código em repositório institucional | 🏛️ | Esta pasta **ainda não é um repositório git**. Criar o repositório no local indicado pela SETIC e dar acesso de leitura à Secretaria. |
| 8.1.7 / 9.4 Desativação e exportação | ✅ 📄 | `scripts/exportar_dados.py` (um CSV por tabela, sem hash de senha) e `docs/IMPLANTACAO.md` §7. |
| 8.2.3 Backup | 📄 | Volumes: nenhum. Basta o backup do PostgreSQL. |
| 9.1 Comunicar incidentes | 🏛️ | A trilha `auditoria` e o log de acesso dão o material para investigar. |
| 9.2 Prazos de correção (7 dias crítica, 30 dias alta) | 🏛️ 📄 | Processo de nova versão em `docs/IMPLANTACAO.md` §5. |
| 9.5 Aceite formal no SEI | 🏛️ | — |

## Pendências fora desta pasta (ação do responsável técnico)

Antes de qualquer repositório institucional receber o código, estes arquivos da pasta-mãe
(`gestao-estagios-fono/`) e do v2 **precisam ser apagados ou guardados fora do
repositório**. Eles contêm senha ou dado real:

- `contas.txt`, `teste.txt`: senhas de contas em texto puro.
- `projeto-estagios-v2.zip` (58 MB): cópia do v2, provavelmente com `.env`.
- `projeto-estagios-v2/.env`: senha do banco e `SECRET_KEY`.
- `dados_teste_alunos (1).txt`, `docs/ESPELHO GERAL ESTÁGIOS 2026 ... .docx`: dados da
  comissão.
- `docs/seed_v2.sql` **(nesta pasta)**: nomes e e-mails reais de docentes e preceptores. Fica
  fora da imagem pelo `.dockerignore`. Decidir se vai para o repositório institucional, que
  tem acesso restrito, ou se é entregue à parte na implantação.

As contas de desenvolvimento (`coordenacao@ufcspa.edu.br` com senha conhecida etc.) **não
podem existir no banco de produção**. Lá, a conta nasce só pelo `scripts/criar_usuario.py`.

## Backlog de endurecimento (não bloqueia a entrega)

- Mover o JS inline dos templates (tema, modais, `onclick`) para `static/js` e tirar
  `'unsafe-inline'` da CSP.
- Revogação imediata de sessão sem trocar a `SECRET_KEY` (exigiria sessão em banco).
- Atualizar o htmx 1.9.12 para a série 2.x (tem mudanças incompatíveis; exige revisar as
  telas).
