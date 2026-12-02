# Gestão de Estágios — Fonoaudiologia

> Sistema web que substitui uma planilha Excel na montagem da escala anual de estágios de um curso de Fonoaudiologia: um motor de escalonamento com restrições, simulação de cenários e ajuste manual validado em tempo real.

![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)
![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-2.x-D71F00)
![HTMX](https://img.shields.io/badge/HTMX-3366CC)
![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white)
![pytest](https://img.shields.io/badge/tests-pytest-0A9EDC?logo=pytest&logoColor=white)

<!-- Coloque aqui 2 ou 3 prints/GIF: painel, montagem da escala, sugestões do simulador -->

---

## O problema

Todo ano a comissão de estágios precisa distribuir dezenas de alunos entre **37 locais de prática** (clínicas, hospitais, unidades de saúde), cada um com dia, turno, capacidade e número de encontros próprios. Cada aluno precisa cumprir a carga horária de **todas** as suas áreas dentro do ano, e a escala precisa respeitar o calendário (feriados, férias, afastamentos de preceptores).

Isso era feito à mão numa planilha. O resultado: dias de trabalho, conflitos de horário descobertos tarde e nenhuma resposta para a pergunta mais importante — **"dá para todo mundo concluir este ano? Se não, o que precisamos abrir?"**

## A solução

Uma aplicação web em que a coordenação:

1. **Cadastra a oferta** num assistente de 10 passos (eventos, afastamentos, áreas, locais, alunos).
2. **Valida a grade antes de gerar**: o sistema avisa quais locais não fecham grupo, onde há conflito de horário e se a oferta comporta a demanda.
3. **Gera a escala** com um motor determinístico.
4. **Ajusta manualmente**: cada movimento é checado contra as regras antes de ser aplicado; se violar, o sistema recusa, explica o porquê e sugere a primeira alternativa viável.
5. **Opera o ano**: feriado novo, preceptor afastado ou local desativado geram uma *pendência de remanejo* que mostra o impacto antes de aplicar.

---

## Destaques técnicos

### Motor de escalonamento "grade-primeiro"
Em vez de alocar aluno por aluno, o motor primeiro **materializa todos os grupos possíveis** (com datas reais, derivadas do calendário) e só depois os preenche. Isso dá **uma única fonte de verdade para as datas**: mudar quem está na fila nunca redesenha o calendário.

```
oferta + calendário ──► molde (função pura) ──► preenchimento ──► consolidação ──► escala
                         grupos com datas        cobertura,        "sempre tentar
                                                  depois ocupação    fechar" grupos
```

- **Objetivo lexicográfico:** primeiro maximizar alunos que concluem *todas* as áreas, depois a ocupação dos grupos.
- **Mais restrito primeiro:** as áreas de cada aluno são resolvidas da mais escassa para a mais folgada.
- **Restrições rígidas e invioláveis** (inclusive no ajuste manual): sem sobreposição, intervalo mínimo de 1h30 entre sessões no mesmo dia, teto de 30 h na **semana de pico** (janelas sobrepostas, não soma simples) e bloqueio de locais por aluno.
- **Fila com causa:** quem não coube sai classificado como *conflito de horário*, *falta de capacidade* ou *área sem grupo* — porque cada causa tem um remédio diferente.

### Simulador de cenários ("o que abrir?")
Contar vagas não responde se o ciclo fecha: um aluno pode ter vaga em todas as áreas e ainda assim não conseguir encaixá-las juntas no relógio. O sistema:

- roda **busca exata com poda e memoização por currículo** para saber quem consegue fechar o ano;
- executa o **próprio motor** sobre cópias do molde (~0,1–0,3 s por rodada) para medir hipóteses como *"abrir esta área também na quinta"* ou *"+1 aluno por grupo"*;
- monta um **plano combinado por seleção progressiva**, medindo cada degrau (somar ganhos isolados dava resposta errada: nenhuma mudança sozinha ajudava, três juntas fechavam o ciclo);
- respeita um **orçamento de tempo**, com rodízio entre áreas para que o corte nunca esconda uma área inteira.

### Trilha de auditoria automática
Toda inclusão, alteração e exclusão é registrada com **quem, quando, IP e o antes→depois**, sem nenhuma chamada espalhada pelo código:

- eventos `after_flush` e `do_orm_execute` do SQLAlchemy (inclusive `UPDATE`/`DELETE` em lote);
- usuário e rota propagados por `ContextVar` a partir de um middleware;
- gravado **na mesma transação** (rollback = sem registro fantasma);
- trigger no PostgreSQL impede editar o histórico; campos sensíveis são mascarados.

### Segurança
- Autenticação com **JWT em cookie `httponly`**, perfil reconferido a cada requisição, bloqueio por força bruta.
- Autorização em três camadas: dependência no router, middleware que barra escrita para perfis de leitura e um **teste que varre todas as rotas** e falha se alguma nascer sem proteção.
- Cabeçalhos de segurança (CSP, HSTS, X-Frame-Options), logout por POST, HTMX sem `eval`.
- Dependências **fixadas com hash** e auditadas (`pip-audit`); imagem Docker Alpine, usuário sem privilégio, base fixada por digest, **0 vulnerabilidades críticas/altas** no Trivy.

### Adequação institucional
O sistema passou por avaliação da área de TI da universidade e foi adaptado a uma nota técnica de segurança e LGPD: escopo de acesso controlado por configuração, inventário de dados pessoais, scripts de exportação e de retenção/anonimização, e versões entregues como imagem com tag imutável e changelog.

---

## Arquitetura

```
app/
├── core/        config, banco, JWT, auditoria, logs estruturados
├── models/      SQLAlchemy 2.x — enums mapeados 1:1 para tipos nativos do PostgreSQL
├── services/    regras de negócio, independentes do FastAPI (testáveis isoladas)
│   └── motor/   molde · preenchimento · consolidação · restrições · ajuste · eventos
├── routers/     API JSON + páginas server-rendered com parciais HTMX
└── templates/   Jinja2
alembic/         migrações
tests/           pytest contra PostgreSQL real
docker/          imagem, entrypoint, compose local
```

**Decisões que valem citar:**

- **Server-rendered + HTMX em vez de SPA:** um único time, uma única linguagem, interatividade suficiente sem um segundo projeto de front.
- **Serviços sem dependência de framework:** levantam erros de domínio (`DomainError`, `Conflito`, `NaoEncontrado`) que um handler traduz para HTTP.
- **Molde como função pura:** a parte mais crítica do motor não toca no banco, o que a deixa trivial de testar e barata o bastante para rodar a cada render do diagnóstico.
- **Testes contra PostgreSQL real**, cada um numa transação revertida (savepoints): testa constraints, enums e triggers de verdade, sem mock do banco.

---

## Números

| | |
|---|---|
| Código da aplicação | ~11 mil linhas de Python |
| Testes | 300+ testes (pytest), incluindo um por requisito de segurança |
| Modelo de dados | 10 migrações Alembic, enums nativos do PostgreSQL |
| Especificação do motor | documento de regras com ~600 linhas, referenciado por seção no código |
| Imagem Docker | ~180 MB, ~160 MB de RAM em uso |

---

## Rodando localmente

Pré-requisito: Docker.

```bash
git clone <este-repositorio>
cd gestao-estagios-fono
docker compose -f docker/compose.local.yml up -d --build
docker compose -f docker/compose.local.yml exec app python scripts/seed.py /seed/seed_v2.sql
docker compose -f docker/compose.local.yml exec app python scripts/criar_usuario.py "Seu Nome" voce@exemplo.com coordenacao
# abrir http://localhost:8090
```

Testes:

```bash
docker compose -f docker/compose.local.yml --profile testes run --rm testes
```

---

## Stack

**Back-end:** Python 3.13 · FastAPI · SQLAlchemy 2.x · Alembic · Pydantic · PyJWT · bcrypt
**Banco:** PostgreSQL
**Front-end:** Jinja2 · HTMX · CSS próprio
**Qualidade e entrega:** pytest · Docker (multi-stage, Alpine) · pip-tools com hashes · pip-audit · Trivy

---

## Autor

<!-- Seu nome, LinkedIn e GitHub -->
