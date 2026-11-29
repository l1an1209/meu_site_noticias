/* Faixa de manchetes: loop contínuo, pausa acessível, atualização automática.
   - Velocidade constante (px/s), independente da quantidade de manchetes.
   - Pausa: botão (lembrado no navegador), mouse em cima ou foco do teclado.
   - prefers-reduced-motion: sem animação; lista rolável na horizontal.
   - Atualiza a cada 2 min com a aba visível, só se as manchetes mudarem. */
(function () {
    'use strict';
    const faixa = document.querySelector('[data-faixa]');
    if (!faixa) return;
    const trilha = faixa.querySelector('[data-faixa-trilha]');
    const botao = faixa.querySelector('[data-faixa-pausa]');
    const rotulo = faixa.querySelector('[data-faixa-rotulo]');
    const VELOCIDADE = 48; // px por segundo
    const INTERVALO = 120000;
    const CHAVE = 'portalup:faixa-pausada';
    const semMovimento = window.matchMedia('(prefers-reduced-motion: reduce)');

    function originais() {
        return Array.from(trilha.children).filter((li) => !li.hasAttribute('data-clone'));
    }

    function montarLoop() {
        trilha.querySelectorAll('[data-clone]').forEach((li) => li.remove());
        faixa.classList.remove('is-animada');
        if (semMovimento.matches) {
            faixa.classList.add('is-estatica');
            return;
        }
        faixa.classList.remove('is-estatica');
        const itens = originais();
        if (!itens.length) return;
        // Duplica até a trilha cobrir duas vezes a janela: o loop nunca mostra buraco.
        const janela = faixa.querySelector('.faixa__janela').offsetWidth || window.innerWidth;
        const larguraBase = trilha.scrollWidth;
        const copias = Math.max(1, Math.ceil(janela / Math.max(larguraBase, 1)));
        for (let c = 0; c < copias; c += 1) {
            itens.forEach((li) => {
                const clone = li.cloneNode(true);
                clone.setAttribute('data-clone', '');
                clone.setAttribute('aria-hidden', 'true');
                clone.querySelectorAll('a').forEach((a) => a.setAttribute('tabindex', '-1'));
                trilha.appendChild(clone);
            });
        }
        const deslocamento = larguraBase;
        faixa.style.setProperty('--faixa-desloc', `-${deslocamento}px`);
        faixa.style.setProperty('--faixa-dur', `${Math.max(deslocamento / VELOCIDADE, 12).toFixed(1)}s`);
        // Reinicia a animação do zero.
        void trilha.offsetWidth;
        faixa.classList.add('is-animada');
    }

    function aplicarPausa(pausada) {
        faixa.classList.toggle('is-pausada', pausada);
        botao.setAttribute('aria-pressed', pausada ? 'true' : 'false');
        const texto = pausada ? 'Retomar manchetes' : 'Pausar manchetes';
        botao.setAttribute('aria-label', texto);
        botao.title = texto;
    }

    botao.addEventListener('click', () => {
        const pausada = !faixa.classList.contains('is-pausada');
        aplicarPausa(pausada);
        try { localStorage.setItem(CHAVE, pausada ? '1' : '0'); } catch (e) { /* modo privado */ }
    });
    try { aplicarPausa(localStorage.getItem(CHAVE) === '1'); } catch (e) { aplicarPausa(false); }

    function criarItem(item) {
        const li = document.createElement('li');
        li.className = 'faixa__item' + (item.urgente ? ' is-urgente' : '');
        const a = document.createElement('a');
        a.href = item.url;
        if (item.urgente || item.categoria) {
            const tag = document.createElement('span');
            tag.className = item.urgente ? 'faixa__selo' : 'faixa__cat';
            tag.textContent = item.urgente ? 'Urgente' : item.categoria;
            a.appendChild(tag);
        }
        const titulo = document.createElement('span');
        titulo.className = 'faixa__titulo';
        titulo.textContent = item.titulo;
        a.appendChild(titulo);
        if (item.quando) {
            const tempo = document.createElement('time');
            tempo.className = 'faixa__quando';
            tempo.dateTime = item.publicado || '';
            tempo.textContent = item.quando;
            a.appendChild(tempo);
        }
        li.appendChild(a);
        return li;
    }

    let assinatura = originais().map((li) => li.querySelector('a').getAttribute('href')).join('|')
        + originais().map((li) => (li.classList.contains('is-urgente') ? 'u' : '')).join('');

    async function atualizar() {
        if (document.hidden || !faixa.dataset.url) return;
        try {
            const resposta = await fetch(faixa.dataset.url, { headers: { Accept: 'application/json' }, credentials: 'same-origin' });
            if (!resposta.ok) return;
            const dados = await resposta.json();
            const itens = Array.isArray(dados.itens) ? dados.itens : [];
            if (!itens.length) return;
            const nova = itens.map((i) => i.url).join('|') + itens.map((i) => (i.urgente ? 'u' : '')).join('');
            if (nova === assinatura) return;
            assinatura = nova;
            trilha.replaceChildren(...itens.map(criarItem));
            const urgente = Boolean(itens[0] && itens[0].urgente);
            faixa.classList.toggle('faixa--urgente', urgente);
            if (rotulo) rotulo.textContent = urgente ? 'Urgente' : 'Agora';
            montarLoop();
        } catch (e) { /* rede instável: tenta no próximo ciclo */ }
    }

    let espera;
    window.addEventListener('resize', () => {
        clearTimeout(espera);
        espera = setTimeout(montarLoop, 250);
    });
    semMovimento.addEventListener('change', montarLoop);
    document.addEventListener('visibilitychange', () => { if (!document.hidden) atualizar(); });
    if (document.fonts && document.fonts.ready) {
        document.fonts.ready.then(montarLoop);
    } else {
        montarLoop();
    }
    setInterval(atualizar, INTERVALO);
})();
