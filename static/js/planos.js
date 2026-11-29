/* /comece/: no celular a tabela de comparação mostra um plano por vez,
   escolhido nos botões acima dela. Sem JS, a tabela rola na horizontal. */
(function () {
    'use strict';
    const grupo = document.querySelector('[data-pl-pick]');
    const caixa = document.querySelector('[data-pl-compare]');
    if (!grupo || !caixa) return;
    const botoes = Array.from(grupo.querySelectorAll('button[data-col]'));
    const celulas = Array.from(caixa.querySelectorAll('[data-col]'));
    const estreito = window.matchMedia('(max-width: 720px)');

    const mostrar = (col) => {
        botoes.forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.col === col)));
        celulas.forEach((c) => c.classList.toggle('is-off', c.dataset.col !== col));
    };
    const atual = () => (botoes.find((b) => b.getAttribute('aria-pressed') === 'true') || botoes[0]).dataset.col;

    const aplicar = () => {
        const um = estreito.matches;
        grupo.hidden = !um;
        caixa.classList.toggle('pl-compare--one', um);
        if (um) mostrar(atual());
        else celulas.forEach((c) => c.classList.remove('is-off'));
    };

    botoes.forEach((b) => b.addEventListener('click', () => mostrar(b.dataset.col)));
    estreito.addEventListener('change', aplicar);
    aplicar();
})();
