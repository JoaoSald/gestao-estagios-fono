/* app.js — JS mínimo da FASE 5: tema, drawer mobile, toasts (HX-Trigger) e modal.
   Sem framework. HTMX cuida das interações de dados. */
(function () {
  'use strict';

  // ---- Tema (claro/escuro) -------------------------------------------------
  function toggleTema() {
    var cur = document.documentElement.getAttribute('data-theme');
    var novo = cur === 'dark' ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', novo);
    try { localStorage.setItem('tema', novo); } catch (e) {}
  }

  // ---- Toast ---------------------------------------------------------------
  function toast(msg, tipo) {
    var cont = document.getElementById('toast-container');
    if (!cont) return;
    var el = document.createElement('div');
    el.className = 'toast toast-' + (tipo || 'info');
    el.textContent = msg;
    cont.appendChild(el);
    // Mensagem longa (ex.: o efeito medido do grupo intensivo, "antes → depois") precisa
    // de tempo de leitura: ~55ms por caractere, entre 3,2s e 9s.
    var ms = Math.min(9000, Math.max(3200, String(msg).length * 55));
    setTimeout(function () {
      el.style.opacity = '0'; el.style.transform = 'translateX(20px)';
      setTimeout(function () { el.remove(); }, 250);
    }, ms);
  }

  // ---- Modal ---------------------------------------------------------------
  function fecharModal() {
    var root = document.getElementById('modal-root');
    if (root) root.innerHTML = '';
  }

  // ---- Ligações de UI (delegadas — sobrevivem a swaps do HTMX) -------------
  document.addEventListener('click', function (e) {
    var t = e.target.closest ? e.target.closest('[id]') : null;
    var id = t ? t.id : null;
    if (id === 'btn-tema') { toggleTema(); return; }
    if (id === 'btn-menu') {
      var sb = document.getElementById('sidebar'); var bk = document.getElementById('drawer-back');
      if (sb) sb.classList.add('open'); if (bk) bk.classList.add('show');
      return;
    }
    if (id === 'drawer-back') {
      var sb2 = document.getElementById('sidebar'); var bk2 = document.getElementById('drawer-back');
      if (sb2) sb2.classList.remove('open'); if (bk2) bk2.classList.remove('show');
      return;
    }
    // fechar modal ao clicar no backdrop (exceto modais estáticos) ou num [data-close]
    if (e.target.classList && e.target.classList.contains('modal-backdrop')) {
      if (!e.target.hasAttribute('data-static')) fecharModal();
      return;
    }
    if (e.target.closest && e.target.closest('[data-close]')) { fecharModal(); return; }
    // login (stub): olho da senha (alterna visibilidade E o ícone) + avisos
    if (id === 'btn-eye') {
      var s = document.getElementById('login-senha');
      if (!s) return;
      var mostrar = s.type === 'password';
      s.type = mostrar ? 'text' : 'password';
      var eye = '<path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/>';
      var eyeOff = '<path d="M9.9 4.24A9.1 9.1 0 0 1 12 4c6.5 0 10 8 10 8a18.5 18.5 0 0 1-2.16 3.19M6.6 6.6A18.5 18.5 0 0 0 2 12s3.5 7 10 7a9.1 9.1 0 0 0 5.4-1.6"/><path d="M14.12 14.12a3 3 0 1 1-4.24-4.24"/><path d="M2 2l20 20"/>';
      t.innerHTML = '<span class="ic"><svg viewBox="0 0 24 24" width="1em" height="1em" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">' + (mostrar ? eyeOff : eye) + '</svg></span>';
      t.setAttribute('aria-label', mostrar ? 'Ocultar senha' : 'Mostrar senha');
      return;
    }
    if (id === 'btn-google') { toast('Login com Google ainda não disponível na demonstração', 'info'); return; }
    if (id === 'login-forgot') { e.preventDefault(); toast('Para redefinir a senha, procure o responsável técnico do sistema.', 'info'); return; }
  });

  document.addEventListener('keydown', function (e) {
    // Esc fecha o modal, exceto quando ele é estático (ex.: cadastro de aluno).
    if (e.key !== 'Escape') return;
    if (document.querySelector('.modal-backdrop[data-static]')) return;
    fecharModal();
  });

  // ---- Eventos vindos do servidor via HX-Trigger ---------------------------
  document.body.addEventListener('toast', function (e) {
    var d = e.detail || {}; toast(d.msg || d.value || '', d.tipo || 'info');
  });
  document.body.addEventListener('fechar-modal', fecharModal);

  // ---- Busca ao vivo no cliente (listas de alunos) -------------------------
  // Filtra as linhas [data-nome] dentro do [data-lista-wrap] que contém o input.
  window.filtrarLista = function (input) {
    var termo = (input.value || '').trim().toLowerCase();
    var box = input.closest('[data-lista-wrap]');
    if (!box) return;
    var linhas = box.querySelectorAll('[data-nome]');
    var visiveis = 0;
    linhas.forEach(function (el) {
      var hit = el.getAttribute('data-nome').indexOf(termo) !== -1;
      el.style.display = hit ? '' : 'none';
      if (hit) visiveis++;
    });
    var vazio = box.querySelector('[data-vazio-busca]');
    if (vazio) vazio.style.display = (visiveis === 0 && termo) ? '' : 'none';
  };

  // ---- Validador de locais: atalho do nº sugerido -------------------------
  // Não há filtro no cliente: o painel já vem só com os locais a resolver.
  // ↧ usar N: preenche o input de encontros da MESMA linha e salva.
  window.usarSugerido = function (btn, n) {
    var td = btn.closest('td');
    var input = td && td.querySelector('input[name=numero_encontros]');
    if (!input) return;
    input.value = n;
    var form = input.closest('form');
    if (form && window.htmx) window.htmx.trigger(form, 'submit');
  };

  // ---- Filtro de locais na Revisão (etapa 10): mostra só as caixas do local -----
  window.filtrarGruposLocal = function (sel) {
    var v = sel.value;
    var root = sel.closest ? document.querySelector('[data-grupos-root]') : null;
    if (!root) return;
    root.querySelectorAll('[data-filtro-local]').forEach(function (c) {
      c.style.display = (v === 'todos' || c.getAttribute('data-filtro-local') === v) ? '' : 'none';
    });
    root.querySelectorAll('[data-grupo-area]').forEach(function (a) {
      var cards = a.querySelectorAll('[data-filtro-local]');
      var visivel = Array.prototype.some.call(cards, function (c) { return c.style.display !== 'none'; });
      a.style.display = visivel ? '' : 'none';
    });
  };

  // ---- Montagem dos grupos: drag-and-drop (passo 9 do bootstrap) -----------
  // Delegado no document para sobreviver aos swaps do HTMX.
  var arrastando = null;
  document.addEventListener('dragstart', function (e) {
    var chip = e.target.closest && e.target.closest('[data-aluno]');
    if (!chip) return;
    arrastando = chip.getAttribute('data-aluno');
    try { e.dataTransfer.setData('text/plain', arrastando); e.dataTransfer.effectAllowed = 'move'; } catch (_) {}
    chip.style.opacity = '0.4';
  });
  document.addEventListener('dragend', function (e) {
    var chip = e.target.closest && e.target.closest('[data-aluno]');
    if (chip) chip.style.opacity = '';
  });
  document.addEventListener('dragover', function (e) {
    var dz = e.target.closest && e.target.closest('[data-grupo]');
    if (!dz) return;
    e.preventDefault(); e.dataTransfer.dropEffect = 'move';
    dz.style.outline = '2px solid var(--brand-400)';
  });
  document.addEventListener('dragleave', function (e) {
    var dz = e.target.closest && e.target.closest('[data-grupo]');
    if (dz) dz.style.outline = '';
  });
  document.addEventListener('drop', function (e) {
    var dz = e.target.closest && e.target.closest('[data-grupo]');
    if (!dz) return;
    e.preventDefault(); dz.style.outline = '';
    var aluno = arrastando || (e.dataTransfer && e.dataTransfer.getData('text/plain'));
    arrastando = null;
    if (!aluno || !window.htmx) return;
    window.htmx.ajax('POST', '/ui/montagem/colocar', {
      target: '#montagem-board', swap: 'innerHTML',
      values: { grupo_id: dz.getAttribute('data-grupo'), aluno_id: aluno },
    });
  });

  // ---- Form do local: vários dias da semana no mesmo cadastro --------------
  // Cada linha [data-dia-linha] vira um local (slot) no Salvar. O botão de salvar
  // diz quantos serão criados, para o "1 cadastro → N locais" não ser surpresa.
  function rotularSalvarDias(box) {
    var form = box.closest('form');
    var btn = form && form.querySelector('button[type="submit"]');
    if (!btn) return;
    var n = box.querySelectorAll('[data-dia-linha]').length;
    btn.textContent = n > 1 ? 'Salvar ' + n + ' locais' : 'Salvar';
    box.querySelectorAll('[data-rm-dia]').forEach(function (b) { b.disabled = n <= 1; });
  }
  document.addEventListener('click', function (e) {
    var add = e.target.closest && e.target.closest('[data-add-dia]');
    var rm = e.target.closest && e.target.closest('[data-rm-dia]');
    if (!add && !rm) return;
    var box = (add || rm).closest('[data-dias]');
    if (!box) return;
    var lista = box.querySelector('[data-dias-lista]');
    if (add) {
      var modelo = box.querySelector('template[data-dia-modelo]');
      var nova = modelo.content.firstElementChild.cloneNode(true);
      // A nova linha herda turno e horário da última (o caso comum é só o dia mudar).
      var ultima = lista.lastElementChild;
      if (ultima) {
        ['turno', 'hora_inicio', 'hora_fim'].forEach(function (n) {
          nova.querySelector('[name="' + n + '"]').value = ultima.querySelector('[name="' + n + '"]').value;
        });
        var dia = ultima.querySelector('[name="dia_semana"]');
        if (dia.selectedIndex < dia.options.length - 1) {
          nova.querySelector('[name="dia_semana"]').selectedIndex = dia.selectedIndex + 1;
        }
      }
      lista.appendChild(nova);
    } else if (lista.querySelectorAll('[data-dia-linha]').length > 1) {
      rm.closest('[data-dia-linha]').remove();
    }
    rotularSalvarDias(box);
  });
  // Modal reaberto com erro (lote repreenchido): o rótulo já nasce com a contagem certa.
  document.body.addEventListener('htmx:afterSwap', function () {
    document.querySelectorAll('[data-dias]').forEach(function (box) {
      if (box.querySelector('[data-add-dia]')) rotularSalvarDias(box);
    });
  });

  // ---- Toggles .segmented: o destaque azul acompanha o botão clicado ---------
  // Alguns toggles ficam no shell da página e o clique só troca o conteúdo (que
  // não contém o toggle), então a classe .active nunca era atualizada. Marcamos
  // aqui na hora (delegado, sobrevive aos swaps do HTMX).
  document.addEventListener('click', function (e) {
    var btn = e.target.closest && e.target.closest('.segmented button');
    if (!btn) return;
    var seg = btn.closest('.segmented');
    if (!seg) return;
    seg.querySelectorAll('button').forEach(function (b) { b.classList.remove('active'); });
    btn.classList.add('active');
  });
})();
