/* Curtir, comentar e compartilhar nas matérias (abertos a qualquer visitante). */
(function () {
    'use strict';

    let toastEl = null;
    let toastTimer = null;
    function aviso(texto) {
        if (!toastEl) {
            toastEl = document.createElement('div');
            toastEl.setAttribute('role', 'status');
            toastEl.setAttribute('aria-live', 'polite');
            toastEl.style.cssText = 'position:fixed;left:50%;bottom:84px;transform:translateX(-50%);' +
                'background:#0f172a;color:#fff;padding:.65rem 1.1rem;border-radius:999px;font:600 .9rem/1.2 system-ui,sans-serif;' +
                'z-index:2000;box-shadow:0 6px 20px rgba(0,0,0,.25);opacity:0;transition:opacity .2s;pointer-events:none';
            document.body.appendChild(toastEl);
        }
        toastEl.textContent = texto;
        toastEl.style.opacity = '1';
        clearTimeout(toastTimer);
        toastTimer = setTimeout(() => { toastEl.style.opacity = '0'; }, 2200);
    }

    function copiar(texto) {
        if (navigator.clipboard && window.isSecureContext) {
            return navigator.clipboard.writeText(texto);
        }
        return new Promise((resolve, reject) => {
            const ta = document.createElement('textarea');
            ta.value = texto;
            ta.setAttribute('readonly', '');
            ta.style.cssText = 'position:fixed;left:-9999px';
            document.body.appendChild(ta);
            ta.select();
            let ok = false;
            try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
            document.body.removeChild(ta);
            ok ? resolve() : reject(new Error('copy'));
        });
    }

    window.compartilharNativo = function (titulo) {
        const url = (document.querySelector('link[rel="canonical"]') || {}).href || window.location.href;
        if (navigator.share) {
            navigator.share({ title: titulo, url }).catch(() => {});
        } else {
            copiar(url).then(() => aviso('Link copiado!')).catch(() => window.prompt('Copie o link:', url));
        }
    };

    document.querySelectorAll('[data-copy]').forEach((btn) => {
        btn.addEventListener('click', () => {
            const url = btn.dataset.copy;
            copiar(url).then(() => {
                const span = btn.querySelector('span');
                const antigo = span && span.textContent;
                if (span) span.textContent = 'Copiado!';
                aviso('Link copiado!');
                setTimeout(() => { if (span && antigo) span.textContent = antigo; }, 2000);
            }).catch(() => window.prompt('Copie o link:', url));
        });
    });

    function ligarCurtir(form) {
        if (!form) return;
        form.addEventListener('submit', async (e) => {
            e.preventDefault();
            try {
                const res = await fetch(form.action, {
                    method: 'POST',
                    body: new FormData(form),
                    credentials: 'same-origin',
                    headers: { 'X-Requested-With': 'XMLHttpRequest' },
                });
                if (res.status === 429) { aviso('Muitos cliques seguidos. Tente em instantes.'); return; }
                if (!res.ok) { form.submit(); return; }
                const data = await res.json();
                document.querySelectorAll('[data-curtidas-count]').forEach((el) => { el.textContent = data.total; });
                document.querySelectorAll('[data-curtir-btn]').forEach((btn) => {
                    btn.classList.toggle('active', data.curtiu);
                    btn.classList.toggle('btn-engagement--active', data.curtiu);
                    btn.setAttribute('aria-pressed', data.curtiu ? 'true' : 'false');
                    const icon = btn.querySelector('i');
                    if (icon) {
                        icon.classList.toggle('far', !data.curtiu);
                        icon.classList.toggle('fas', data.curtiu);
                    }
                });
            } catch (err) {
                form.submit();
            }
        });
    }

    ligarCurtir(document.getElementById('formCurtir'));
    ligarCurtir(document.getElementById('formCurtirMobile'));
})();
