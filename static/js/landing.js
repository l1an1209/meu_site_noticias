/* Landing PortalUP: ícones, menu móvel, abas de temas (WAI-ARIA), revelação suave. */
(function () {
    'use strict';
    const doc = document.documentElement;
    const reduzir = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    if (window.lucide) window.lucide.createIcons();

    /* Navegação: sombra ao rolar */
    const nav = document.querySelector('[data-lp-nav]');
    if (nav) {
        const aoRolar = () => nav.classList.toggle('is-scrolled', window.scrollY > 8);
        aoRolar();
        window.addEventListener('scroll', aoRolar, { passive: true });
    }

    /* Menu móvel */
    const botao = document.querySelector('[data-lp-toggle]');
    const menu = document.getElementById('lpMenu');
    if (botao && menu) {
        const fechar = () => { menu.hidden = true; botao.setAttribute('aria-expanded', 'false'); botao.setAttribute('aria-label', 'Abrir menu'); };
        botao.addEventListener('click', () => {
            const abrir = menu.hidden;
            menu.hidden = !abrir;
            botao.setAttribute('aria-expanded', String(abrir));
            botao.setAttribute('aria-label', abrir ? 'Fechar menu' : 'Abrir menu');
        });
        menu.querySelectorAll('a').forEach((a) => a.addEventListener('click', fechar));
        document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !menu.hidden) { fechar(); botao.focus(); } });
    }

    /* Abas de temas: setas, Home/End e clique (padrão WAI-ARIA tabs) */
    document.querySelectorAll('[data-lp-tabs]').forEach((grupo) => {
        const abas = Array.from(grupo.querySelectorAll('[role="tab"]'));
        const ativar = (aba, focar) => {
            abas.forEach((a) => {
                const ativa = a === aba;
                a.classList.toggle('is-active', ativa);
                a.setAttribute('aria-selected', String(ativa));
                a.tabIndex = ativa ? 0 : -1;
                const painel = document.getElementById(a.getAttribute('aria-controls'));
                if (painel) painel.hidden = !ativa;
            });
            if (focar) aba.focus();
        };
        abas.forEach((aba, i) => {
            aba.addEventListener('click', () => ativar(aba, false));
            aba.addEventListener('keydown', (e) => {
                const mapa = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 };
                if (e.key in mapa) { e.preventDefault(); ativar(abas[(i + mapa[e.key] + abas.length) % abas.length], true); }
                if (e.key === 'Home') { e.preventDefault(); ativar(abas[0], true); }
                if (e.key === 'End') { e.preventDefault(); ativar(abas[abas.length - 1], true); }
            });
        });
    });

    /* Aparição suave ao rolar */
    if (!reduzir && 'IntersectionObserver' in window) {
        doc.classList.add('lp-js');
        const obs = new IntersectionObserver((entradas) => {
            entradas.forEach((en) => {
                if (en.isIntersecting) { en.target.classList.add('is-in'); obs.unobserve(en.target); }
            });
        }, { rootMargin: '0px 0px -8% 0px', threshold: 0.08 });
        document.querySelectorAll('.lp-reveal').forEach((el) => obs.observe(el));
    }
})();
