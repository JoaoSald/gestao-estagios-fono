# Histórico de versões

Cada versão corresponde a uma **tag imutável** da imagem de contêiner
(`gestao-estagios-fono:<versão>`). A seção da versão é o texto-base do chamado de
atualização à SETIC (Nota Técnica 02/2026, item 7.5.2). Modelo do chamado em
`docs/IMPLANTACAO.md` § "Nova versão".

Formato de cada versão: **Alterações**, **Variáveis de ambiente**, **Banco de dados**,
**Volumes**.

---

## [1.0.0] — 2026-12-02

Primeira versão entregue à SETIC. Adequação à **Nota Técnica Nº 02/2026 — SETIC**
(matriz completa em `docs/CONFORMIDADE_SETIC.md`). A base funcional é a v2 do sistema.

### Alterações
- **Trilha de auditoria (item 7.4):** toda inclusão, alteração e exclusão de dados é
  registrada automaticamente na tabela `auditoria`, com usuário, data e hora (com fuso), IP
  e rota. O mesmo vale para operações em lote e para os scripts de manutenção. Login, falha
  de login, bloqueio e logout também são registrados. Uma linha da trilha não pode ser
  alterada (gatilho no banco).
- **Log de acesso (item 7.4):** uma linha JSON por requisição em stdout (usuário, IP,
  método, caminho, status, duração).
- **Escopo de uso (item 7.1):** só a coordenação entra (`PERFIS_PERMITIDOS`); em produção
  há no máximo **uma** conta ativa (`MAX_USUARIOS_ATIVOS`); o botão de SSO foi retirado.
- **Segurança (item 7.5):**
  - Bloqueio de login após 5 falhas em 15 minutos.
  - Cabeçalhos de segurança (CSP, X-Frame-Options, nosniff, HSTS em produção) e
    `Cache-Control: no-store`.
  - Logout passou a ser POST.
  - `/docs` desligado em produção, e `/health` não expõe mais o ambiente.
  - htmx sem `eval`.
  - `python-jose` trocado por **PyJWT**. O token exige `exp`, `iat` e `sub`.
- **Configuração (item 7.3):**
  - Em produção a aplicação não sobe com `SECRET_KEY` ausente, de exemplo ou curta.
  - `APP_ENV` só aceita `dev` ou `prod`.
- **Dados pessoais (item 7.2):**
  - Aviso de vedação de dado de saúde nos campos de texto livre, com motivo limitado a 120
    caracteres.
  - Novos scripts: `scripts/retencao.py` (anonimização e expurgo por prazo) e
    `scripts/exportar_dados.py` (exportação completa para a desativação, item 9.4).
- **Rede interna (item 7.1.3):** a fonte Inter é servida pelo próprio sistema. A página
  não acessa nenhum serviço externo.
- **Entrega (item 7.3):**
  - Dockerfile multi-estágio sobre `python:3.13-alpine3.22`, com base fixada por digest,
    usuário sem privilégio, sem pip e sem setuptools, e HEALTHCHECK. Imagem linux/amd64 de
    178 MB. Trivy: 0 críticas e 0 altas (`docs/varreduras/`).
  - Dependências com versões exatas e hashes (`requirements.txt` gerado por pip-compile).
  - Guia `docs/IMPLANTACAO.md`.
- **Scripts:**
  - `seed.py` recusa apagar um banco com alunos sem `--forcar` e aceita arquivo externo.
  - Novo `desativar_usuario.py`.

### Variáveis de ambiente
- **Novas:** `PERFIS_PERMITIDOS`, `MAX_USUARIOS_ATIVOS`, `LOGIN_MAX_TENTATIVAS`,
  `LOGIN_JANELA_MINUTOS`, `EXPOR_DOCS_API`, `LOG_LEVEL`, `LOG_FORMATO`.
- **Lidas pelo entrypoint da imagem:** `PORTA`, `WEB_CONCURRENCY`, `FORWARDED_ALLOW_IPS`,
  `MIGRAR_NA_SUBIDA`.
- **Alteradas:** `APP_ENV` agora só aceita `dev` ou `prod`. `SECRET_KEY` passou a ser
  obrigatória em `prod`.

### Banco de dados
- Migration `f3c3aea6defe`: cria a tabela `auditoria`, seus índices e o gatilho
  `trg_auditoria_somente_inclusao`.

### Volumes
- Nenhum. A aplicação não grava em disco; todo o estado fica no PostgreSQL.
