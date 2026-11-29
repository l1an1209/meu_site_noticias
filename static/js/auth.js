/* Telas de autenticação: mostrar/ocultar senha, aviso de Caps Lock,
   envio sem clique duplo e foco no primeiro campo com erro. Sem enviar nada. */
(function () {
    'use strict';

    document.querySelectorAll('[data-au-toggle]').forEach((botao) => {
        const input = document.getElementById(botao.getAttribute('aria-controls'));
        if (!input) return;
        botao.addEventListener('click', () => {
            const mostrar = input.type === 'password';
            input.type = mostrar ? 'text' : 'password';
            botao.setAttribute('aria-pressed', String(mostrar));
            const rotulo = mostrar ? 'Ocultar senha' : 'Mostrar senha';
            botao.setAttribute('aria-label', rotulo);
            botao.title = rotulo;
            input.focus({ preventScroll: true });
            const fim = input.value.length;
            try { input.setSelectionRange(fim, fim); } catch (e) { /* tipos sem seleção */ }
        });
    });

    document.querySelectorAll('.au-input--senha').forEach((input) => {
        const aviso = input.closest('.au-field')?.querySelector('[data-au-caps]');
        if (!aviso) return;
        const checar = (e) => {
            if (typeof e.getModifierState === 'function') aviso.hidden = !e.getModifierState('CapsLock');
        };
        input.addEventListener('keydown', checar);
        input.addEventListener('keyup', checar);
        input.addEventListener('blur', () => { aviso.hidden = true; });
    });

    document.querySelectorAll('[data-au-form]').forEach((form) => {
        form.addEventListener('submit', (e) => {
            const botao = form.querySelector('[data-au-submit]');
            if (!botao) return;
            if (botao.getAttribute('aria-busy') === 'true') { e.preventDefault(); return; }
            botao.setAttribute('aria-busy', 'true');
            const texto = botao.querySelector('span');
            if (texto && botao.dataset.auEnviando) texto.textContent = botao.dataset.auEnviando;
            // Se o navegador voltar à página pelo histórico, reativa o botão.
            window.addEventListener('pageshow', () => botao.removeAttribute('aria-busy'), { once: true });
        });
    });

    const invalido = document.querySelector('.au-input[aria-invalid="true"]');
    if (invalido) invalido.focus();
})();
