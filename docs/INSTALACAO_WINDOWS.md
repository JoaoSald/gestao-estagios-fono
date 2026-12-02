# Instalação e teste no Windows

Este guia leva do repositório vazio até o sistema rodando e testado no Windows. **Tudo roda
no Docker**, então não é preciso instalar Python nem PostgreSQL. Os comandos são para o
**PowerShell**.

## 0. Pré-requisitos (uma vez só)

1. **Windows 10 22H2 ou Windows 11**, com virtualização ligada na BIOS. Para conferir: Gerenciador
   de Tarefas → Desempenho → CPU → "Virtualização: Habilitado".
2. **WSL 2.** No PowerShell **como administrador**, rode `wsl --install` e reinicie o PC.
3. **Docker Desktop**: https://www.docker.com/products/docker-desktop/. Na instalação,
   marque "Use WSL 2". Abra o Docker Desktop e espere o ícone da baleia ficar parado.
4. **Git for Windows**: https://git-scm.com/download/win. Pode aceitar os padrões.
5. Opcional: **VS Code**, para editar o código.

Confira no PowerShell:

```powershell
docker version          # precisa mostrar "Server:"; se der erro, o Docker Desktop não está aberto
docker compose version
git --version
```

## 1. Criar o repositório

O código está hoje no Mac, na pasta `projeto-estagios-v3`. O caminho recomendado é criar o
repositório **a partir do Mac**, enviar para um servidor git e **clonar** no Windows. Assim
nada de `.env` ou `.venv` viaja junto.

### 1a. No Mac, uma vez

Antes, crie um repositório **privado e vazio** no servidor que a SETIC indicar (o GitLab
institucional, por exemplo), sem README. Copie a URL dele. Depois:

```bash
cd ".../gestao-estagios-fono/projeto-estagios-v3"
git init -b main
git add .
git status          # CONFIRA: não pode aparecer .env, .venv, *.zip, contas.txt
git check-ignore .env .venv   # tem que imprimir os dois nomes (= ignorados)
git commit -m "v1.0.0 — adequação à Nota Técnica 02/2026 (SETIC)"
git remote add origin <URL-DO-REPOSITORIO>
git push -u origin main
```

> **`docs/seed_v2.sql`** tem nomes e e-mails reais de docentes. Num repositório privado
> institucional, ele pode ir junto, e o teste local depende dele (passo 4). Se decidirem
> deixá-lo fora: rode `git rm --cached docs/seed_v2.sql`, acrescente a linha
> `docs/seed_v2.sql` ao `.gitignore` e faça commit. No Windows, copie o arquivo à mão para
> `docs\` depois de clonar.

### 1b. No Windows

```powershell
cd $HOME\Documents
git clone <URL-DO-REPOSITORIO> projeto-estagios-v3
cd projeto-estagios-v3
code .              # opcional: abre no VS Code
```

> O arquivo `.gitattributes` garante que os scripts `.sh` cheguem com quebra de linha LF.
> Sem isso, o contêiner não sobe (erro `/bin/sh^M`). Se você copiou a pasta por pendrive ou
> OneDrive em vez de clonar e der esse erro, clone de novo.

## 2. Subir o sistema

Rode todos os comandos **dentro da pasta `projeto-estagios-v3`**:

```powershell
docker compose -f docker/compose.local.yml up -d --build
docker compose -f docker/compose.local.yml ps
```

Espere as duas linhas mostrarem `(healthy)`, o que leva de 20 a 60 segundos na primeira vez.
Esse comando:
- sobe um PostgreSQL 18 (serviço `db`);
- constrói a imagem da aplicação;
- aplica as migrations (`MIGRAR_NA_SUBIDA=1`);
- publica o sistema em **http://localhost:8090**.

Se a porta 8090 estiver ocupada, use outra:

```powershell
$env:PORTA_LOCAL = "9000"; docker compose -f docker/compose.local.yml up -d
```

## 3. Carregar os catálogos (áreas, docentes, locais)

```powershell
docker compose -f docker/compose.local.yml exec app python scripts/seed.py /seed/seed_v2.sql
```

O resultado esperado termina em `[OK] Seed aplicado` e mostra `locais : 37`.

## 4. Criar a conta de acesso

```powershell
docker compose -f docker/compose.local.yml exec app python scripts/criar_usuario.py "Seu Nome" seu.email@ufcspa.edu.br coordenacao
```

O script pede a senha duas vezes, com no mínimo 8 caracteres. Nada aparece enquanto você digita.

> Só é permitida **uma** conta ativa (Nota Técnica, item 7.1). Para trocar de usuária, rode
> `python scripts/desativar_usuario.py email-antigo` e depois crie a nova.

## 5. Usar

Abra **http://localhost:8090** e entre com o e-mail e a senha do passo 4. No primeiro acesso
o sistema mostra a tela de boas-vindas para abrir o ciclo.

## 6. Rodar os testes automáticos

```powershell
docker compose -f docker/compose.local.yml --profile testes run --rm testes
```

Esse comando cria o banco separado `estagios_teste` (não mexe nos dados do passo 5), instala as
dependências e roda os ~330 testes. Leva cerca de 1 minuto na primeira vez e uns 30 segundos
depois.

- **Resultado esperado hoje:** cerca de `320 passed` e 11 ou 12 `failed`. As falhas são
  antigas, herdadas do v2, e estão listadas no `CLAUDE.md`. Elas ficam em
  `test_reflow_pendencias.py`, `test_ajustes_ui`, `test_alunos`, `test_motor_eventos` e
  `test_bootstrap_oferta`.
- **Rodar só os testes da Nota Técnica:**

  ```powershell
  docker compose -f docker/compose.local.yml --profile testes run --rm testes tests/test_conformidade.py -v
  ```

  Os 20 precisam passar.

## 7. Conferir a auditoria (item 7.4)

Faça login, cadastre ou altere algo na tela e saia. Depois rode:

```powershell
docker compose -f docker/compose.local.yml exec db psql -U estagios -d estagios_fono -c "select quando, usuario_email, acao, entidade, registro_id, ip, rota from auditoria order by id desc limit 15"
```

Aparecem `login`, `inclusao`, `alteracao` e `logout`, com e-mail, data e hora. O log de acesso
fica em `docker compose -f docker/compose.local.yml logs app`.

## 8. Construir a imagem oficial e varrer (para o chamado à SETIC)

```powershell
# versão = a de app/__init__.py e do CHANGELOG.md
docker build --platform linux/amd64 --build-arg VERSAO=1.0.0 -t gestao-estagios-fono:1.0.0 .

# varredura de vulnerabilidades (item 7.5): o resultado precisa ser 0 HIGH e 0 CRITICAL
docker run --rm -v /var/run/docker.sock:/var/run/docker.sock aquasec/trivy:0.58.1 image --scanners vuln --severity CRITICAL,HIGH gestao-estagios-fono:1.0.0
```

Se preferir o script com as travas (tag repetida, CHANGELOG), use o **Git Bash**:
`./docker/construir_imagem.sh`.

## 9. Parar, voltar e zerar

| Quero... | Comando |
|---|---|
| Parar, mantendo os dados | `docker compose -f docker/compose.local.yml down` |
| Voltar a usar | `docker compose -f docker/compose.local.yml up -d` |
| Atualizar depois de `git pull` | `docker compose -f docker/compose.local.yml up -d --build` |
| **Apagar todos os dados** e começar do zero | `docker compose -f docker/compose.local.yml down -v` (depois repita os passos 2 a 4) |
| Backup do banco local | `docker compose -f docker/compose.local.yml exec db pg_dump -U estagios estagios_fono > backup.sql` |
| Exportar tudo em CSV | `docker compose -f docker/compose.local.yml exec app python scripts/exportar_dados.py /tmp/estagios.zip` e depois `docker compose -f docker/compose.local.yml cp app:/tmp/estagios.zip .` |

## Onde ficam os dados

- **Todo o estado do sistema fica no PostgreSQL.** A aplicação não grava nada em disco.
- No ambiente local, o PostgreSQL guarda os arquivos num **volume do Docker** chamado
  `estagios-local_dados_pg`. Ele **sobrevive** a `down`, à reinicialização do PC e a novos
  `--build`.
- Ele **se perde** nestes casos:
  - `down -v`;
  - remover o volume no Docker Desktop (aba Volumes);
  - "Reset to factory defaults" ou desinstalar o Docker Desktop.
- O ambiente local **não tem backup automático**. É para teste: **não cadastre dados reais
  de alunos nele** (LGPD).
- **Em produção**, o banco é da SETIC e entra na rotina institucional de backup (item 8.2.3).

## Problemas comuns

| Sintoma | Causa e solução |
|---|---|
| `error during connect` ou `daemon is not running` | O Docker Desktop não está aberto. Abra e espere a baleia parar. |
| `Bind for 0.0.0.0:8090 failed: port is already allocated` | A porta está ocupada. Use `$env:PORTA_LOCAL="9000"` antes do `up`. |
| O app reinicia sem parar e o log mostra `/bin/sh^M` | O `.sh` chegou com CRLF. Clone de novo (o `.gitattributes` corrige) ou, no VS Code, troque "CRLF" para "LF" no rodapé e salve. |
| `SECRET_KEY ausente, de exemplo ou curta demais` | A chave está ausente ou curta demais em `APP_ENV=prod`. No compose local ela já vem definida; isso só aparece se alguém alterou o arquivo. |
| O login responde "Muitas tentativas" | É o bloqueio de força bruta (5 erros em 15 minutos). Espere 15 minutos. |
| O seed responde "Recusado: o banco tem N aluno(s)" | É uma proteção. Use `--forcar` **só** se quiser apagar tudo. |
