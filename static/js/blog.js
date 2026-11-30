/* PortalUP · Blog: barra de progresso, sumário ativo e copiar link. */
(function () {
    'use strict';

    var barra = document.querySelector('[data-bl-progresso]');
    var texto = document.querySelector('.bl-texto');
    if (barra && texto) {
        var tique = false;
        var atualizar = function () {
            var r = texto.getBoundingClientRect();
            var total = r.height - window.innerHeight * 0.6;
            var feito = Math.min(1, Math.max(0, -r.top / (total > 0 ? total : 1)));
            barra.style.width = (feito * 100).toFixed(1) + '%';
            tique = false;
        };
        window.addEventListener('scroll', function () {
            if (!tique) { tique = true; window.requestAnimationFrame(atualizar); }
        }, { passive: true });
        atualizar();
    }

    var links = Array.prototype.slice.call(document.querySelectorAll('[data-bl-ancora]'));
    if (links.length && 'IntersectionObserver' in window) {
        var porId = {};
        links.forEach(function (a) { porId[a.getAttribute('href').slice(1)] = a; });
        var obs = new IntersectionObserver(function (entradas) {
            entradas.forEach(function (e) {
                if (!e.isIntersecting) { return; }
                links.forEach(function (a) { a.classList.remove('is-atual'); });
                var alvo = porId[e.target.id];
                if (alvo) { alvo.classList.add('is-atual'); }
            });
        }, { rootMargin: '-90px 0px -70% 0px' });
        Object.keys(porId).forEach(function (id) {
            var h = document.getElementById(id);
            if (h) { obs.observe(h); }
        });
    }

    var copiar = document.querySelector('[data-bl-copiar]');
    if (copiar) {
        copiar.addEventListener('click', function () {
            var rotulo = copiar.querySelector('[data-bl-copiar-texto]');
            var feito = function () {
                if (rotulo) { rotulo.textContent = 'Link copiado'; setTimeout(function () { rotulo.textContent = 'Copiar link'; }, 2200); }
            };
            var url = copiar.getAttribute('data-bl-copiar');
            if (navigator.clipboard && navigator.clipboard.writeText) {
                navigator.clipboard.writeText(url).then(feito, function () {});
            }
        });
    }
})();
