# Inventário de dados pessoais — RASCUNHO PARA VALIDAÇÃO

**Sistema de Gestão de Estágios — Fonoaudiologia UFCSPA**

Atende à Nota Técnica Nº 02/2026 (SETIC), item 7.2.1. O inventário precisa ser
apresentado **antes da implantação** e o Encarregado pelo Tratamento de Dados Pessoais da
Universidade precisa ter ciência dele.

> **Situação:** rascunho técnico. Foi levantado a partir do código (tabelas e campos
> reais). **Finalidade, base legal e prazo de retenção são decisões da unidade
> demandante**, validadas com o Encarregado. As sugestões abaixo são ponto de partida e
> não parecer jurídico.

| | |
|---|---|
| Controladora | Universidade Federal de Ciências da Saúde de Porto Alegre (UFCSPA) |
| Unidade responsável (item 7.2.4) | Curso de Fonoaudiologia, comissão de estágios |
| Responsável institucional | _preencher_ |
| Encarregado ciente em | _data / nº do processo SEI_ |

## 1. Titulares e finalidade

| Titulares | Finalidade do tratamento |
|---|---|
| Estudantes de Fonoaudiologia (7º, 9º e 10º semestres) | Planejar e acompanhar a escala de estágios curriculares obrigatórios: alocação em campos de prática, cumprimento de carga horária, registro de conclusão ou interrupção. |
| Docentes supervisores | Vincular docente a campo de prática e considerar afastamentos (férias, licença) no cálculo das datas. |
| Preceptores (profissionais dos campos) | Idem, para os campos com preceptoria. |
| Usuária do sistema (coordenação) | Autenticação e trilha de auditoria. |

**Base legal sugerida:** LGPD art. 7º, III (execução de políticas públicas e atribuições
legais do poder público), combinado com o art. 23 (tratamento por pessoa jurídica de direito
público, para execução de competência legal: organização do ensino e dos estágios
curriculares, Lei nº 11.788/2008). _Validar com o Encarregado._

## 2. Dados tratados, por tabela

| Tabela | Campos pessoais | Titular | Necessário? (item 7.2.3) | Retenção sugerida |
|---|---|---|---|---|
| `alunos` | `nome`, `matricula`, `email`, `semestre` | estudante | Sim: identificação e fase. O `email` existe para notificações futuras, que não estão implementadas e não estão no escopo. **Pode ser deixado vazio.** | Ciclo + N anos, depois anonimizado (`scripts/retencao.py --anos-ciclos N`) |
| `matriculas` | `motivo_interrupcao` (texto, até 120 caracteres), datas | estudante | Opcional. **Não pode conter dado de saúde** (item 7.2.2). | Apagado junto com a anonimização do ciclo |
| `restricoes_aluno_local` | vínculo aluno × local que ele não pode frequentar | estudante | Sim, para o motor não alocar. **O motivo não é registrado**, só o fato. | Com o ciclo |
| `alocacoes`, `grupo_alunos`, `sessoes` | onde e quando o estudante estagia | estudante | Sim (é a escala) | Com o ciclo (dado estatístico após anonimizar `alunos`) |
| `historico` | `aluno_nome`, `matricula`, áreas e carga cumpridas | estudante | Sim: carry-forward e consulta de egressos | Ciclo + N anos, depois anonimizado |
| `docentes` | `nome`, `email` institucional | docente | Sim: vínculo com campo | Enquanto ativo no catálogo |
| `preceptores` | `nome`, `email` | preceptor | Sim: vínculo com campo | Enquanto ativo no catálogo |
| `afastamentos` | `tipo` (férias/licença/outro), `motivo` (texto, até 120 caracteres), período | docente / preceptor | O período sim; o motivo é opcional. **Não pode conter dado de saúde.** | Apagado junto com a anonimização do ciclo |
| `usuarios` | `nome`, `email`, `matricula`, hash de senha, `ultimo_acesso` | usuária | Sim: autenticação | Enquanto a autorização vigorar |
| `auditoria` | e-mail e id de quem fez, IP, rota, **cópia dos valores alterados** (inclui nomes) | todos acima | Sim: exigência do item 7.4 | M anos (`scripts/retencao.py --anos-auditoria M`). A trilha guarda cópias, então seu prazo não pode passar do prazo dos dados. |
| `fila_remanejo`, `atividade` | texto gerado pelo sistema, que pode citar nome de aluno | estudante | Sim (operação) | Com o ciclo |
| logs em stdout | e-mail, IP, caminho acessado | usuária | Sim (item 7.4) | Política do coletor da SETIC |

**Dados que o sistema não coleta:** CPF, RG, endereço, telefone, data de nascimento e
dados de pacientes. **Dado pessoal sensível é vedado** (item 7.2.2). A interface avisa
isso nos campos de texto livre e limita o tamanho deles.

## 3. Compartilhamento

Nenhum. O sistema roda na rede interna (item 7.1.3), sem integração e sem chamada a serviço
externo. A exportação (`scripts/exportar_dados.py`) só ocorre na desativação, para a
própria unidade.

## 4. Medidas de segurança implementadas

- Acesso restrito a uma usuária autenticada, com senha bcrypt e bloqueio por força bruta.
- Trilha de auditoria de inclusões, alterações, exclusões e acessos (item 7.4).
- Cookie de sessão `HttpOnly`, `SameSite=Lax` e `Secure`, com validade limitada.
  Cabeçalhos de segurança e `Cache-Control: no-store`.
- Hash de senha nunca vai para a trilha nem para a exportação.
- Rotina de anonimização e expurgo por prazo (`scripts/retencao.py`).

## 5. Decisões pendentes da unidade

- [ ] Prazo N (anos após o fim do ciclo) para anonimizar estudantes.
- [ ] Prazo M (anos) da trilha de auditoria.
- [ ] Preencher ou não `alunos.email`. A recomendação é deixar vazio enquanto não houver
      notificação.
- [ ] Ciência do Encarregado e registro no processo SEI.
