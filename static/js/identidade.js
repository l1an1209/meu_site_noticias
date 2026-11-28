/* Personalização do portal: prévia ao vivo, contraste e aviso de alterações.
   Só lê os campos do formulário e mexe na prévia. Não envia nada ao servidor. */
(function () {
    'use strict';
    const form = document.getElementById('identidadeForm');
    const preview = document.getElementById('idtPreview');
    if (!form || !preview) return;

    const $ = (sel) => form.querySelector(sel);
    const HEX = /^#[0-9a-f]{6}$/i;

    /* ---------- cores */
    const cores = {
        cor_primaria: '--pv-primary',
        cor_secundaria: '--pv-secondary',
        cor_destaque: '--pv-accent',
    };

    function luminancia(hex) {
        const c = [1, 3, 5].map((i) => parseInt(hex.substr(i, 2), 16) / 255)
            .map((v) => (v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4)));
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
    }
    function contraste(a, b) {
        const [l1, l2] = [luminancia(a), luminancia(b)].sort((x, y) => y - x);
        return (l1 + 0.05) / (l2 + 0.05);
    }

    const aviso = document.getElementById('idtContrast');
    function avaliarContraste() {
        if (!aviso) return;
        const prim = ($('[name="cor_primaria"]') || {}).value || '';
        const sec = ($('[name="cor_secundaria"]') || {}).value || '';
        const problemas = [];
        if (HEX.test(prim) && contraste(prim, '#ffffff') < 3) problemas.push('o texto branco sobre a cor principal');
        if (HEX.test(sec) && contraste(sec, '#ffffff') < 4.5) problemas.push('o texto branco sobre a cor secundária');
        if (problemas.length) {
            aviso.hidden = false;
            aviso.className = 'idt-contrast is-warn';
            aviso.textContent = 'Atenção: ' + problemas.join(' e ') + ' pode ficar difícil de ler. Prefira um tom mais escuro.';
        } else if (HEX.test(prim) && HEX.test(sec)) {
            aviso.hidden = false;
            aviso.className = 'idt-contrast is-ok';
            aviso.textContent = 'Boa legibilidade: as cores têm contraste suficiente com texto branco.';
        }
    }

    Object.entries(cores).forEach(([nome, varCss]) => {
        const input = $('[name="' + nome + '"]');
        if (!input) return;
        const hex = form.querySelector('[data-hex-for="' + input.id + '"]');
        const aplicar = () => {
            const v = (input.value || '').trim();
            if (!HEX.test(v)) return;
            preview.style.setProperty(varCss, v);
            if (hex) hex.textContent = v.toLowerCase();
            avaliarContraste();
        };
        input.addEventListener('input', aplicar);
        aplicar();
    });

    /* ---------- textos */
    function ligarTexto(nome, alvoSel, padrao) {
        const input = $('[name="' + nome + '"]');
        const alvo = preview.querySelector(alvoSel);
        if (!input || !alvo) return;
        const aplicar = () => { alvo.textContent = (input.value || '').trim() || padrao; };
        input.addEventListener('input', aplicar);
    }
    const nomeAtual = (preview.querySelector('[data-pv-nome]') || {}).textContent || '';
    ligarTexto('nome', '[data-pv-nome]', nomeAtual);
    ligarTexto('slogan', '[data-pv-slogan]', '');
    ligarTexto('texto_rodape', '[data-pv-rodape]', 'Rodapé do portal');

    const nomeInput = $('[name="nome"]');
    const inicial = preview.querySelector('[data-pv-initial]');
    if (nomeInput && inicial) {
        nomeInput.addEventListener('input', () => {
            inicial.textContent = ((nomeInput.value || '').trim().charAt(0) || '·').toUpperCase();
        });
    }

    /* ---------- imagens: prévia local antes do upload */
    form.querySelectorAll('input[type="file"]').forEach((input) => {
        input.addEventListener('change', () => {
            const file = input.files && input.files[0];
            if (!file || !file.type.startsWith('image/')) return;
            const url = URL.createObjectURL(file);
            const box = form.querySelector('[data-preview-for="' + input.id + '"]');
            if (box) box.innerHTML = '<img alt="" src="' + url + '">';
            if (input.name === 'logo') {
                const logo = preview.querySelector('[data-pv-logo]');
                if (logo) logo.innerHTML = '<img alt="" src="' + url + '">';
            }
        });
    });

    /* ---------- layout: marca o card escolhido */
    form.querySelectorAll('input[name="tema"]').forEach((radio) => {
        radio.addEventListener('change', () => {
            form.querySelectorAll('.tema-card').forEach((card) => card.classList.remove('is-selected'));
            const card = radio.closest('.tema-card');
            if (card) card.classList.add('is-selected');
        });
    });

    /* ---------- alterações não salvas */
    const dica = document.getElementById('idtDirty');
    let sujo = false;
    form.addEventListener('input', () => {
        if (sujo) return;
        sujo = true;
        if (dica) {
            dica.classList.add('is-dirty');
            dica.lastChild.textContent = ' Alterações não salvas.';
        }
    });
    form.addEventListener('submit', () => { sujo = false; });
    window.addEventListener('beforeunload', (e) => {
        if (!sujo) return;
        e.preventDefault();
        e.returnValue = '';
    });

    /* ---------- abas: destaca a seção visível */
    const abas = Array.from(document.querySelectorAll('.idt-tabs a'));
    if ('IntersectionObserver' in window && abas.length) {
        const mapa = new Map(abas.map((a) => [a.getAttribute('href').slice(1), a]));
        const obs = new IntersectionObserver((entradas) => {
            entradas.forEach((en) => {
                if (!en.isIntersecting) return;
                abas.forEach((a) => a.classList.remove('is-active'));
                const a = mapa.get(en.target.id);
                if (a) a.classList.add('is-active');
            });
        }, { rootMargin: '-35% 0px -60% 0px' });
        mapa.forEach((_, id) => { const s = document.getElementById(id); if (s) obs.observe(s); });
    }
})();
