/* PortalUP UI core — componentes reutilizáveis sem dependências.
 *
 * Tudo é ativado por atributos data-*, então os templates Django continuam
 * funcionando sem JavaScript (formulários fazem POST normal, links navegam).
 *
 *   data-ui-flash              mensagens do Django viram toasts
 *   data-confirm="texto"       confirmação antes de enviar formulário ou seguir link
 *   data-confirm-ok="Excluir"  rótulo do botão de confirmação
 *   .js-loading-form           desabilita o envio e mostra carregamento
 *   data-validate              validação nativa com feedback em linha
 *   data-count="160"           contador de caracteres para inputs/textarea
 *   data-table-filter="#id"    filtro instantâneo de linhas de tabela
 *   data-copy="texto"          copia para a área de transferência
 *   data-dropzone              arrastar e soltar para input[type=file]
 *   data-autosubmit            envia o formulário ao mudar um select
 */
(function () {
    'use strict';

    const UI = (window.UI = window.UI || {});

    /* ---------------------------------------------------------- Ícones */
    UI.icons = function (root) {
        if (window.lucide && typeof window.lucide.createIcons === 'function') {
            window.lucide.createIcons({ attrs: { 'stroke-width': 1.85 }, root: root || document });
        }
    };

    function icon(name) {
        const i = document.createElement('i');
        i.setAttribute('data-lucide', name);
        return i;
    }

    /* ---------------------------------------------------------- Toasts */
    let toastHost = null;
    const TOAST_ICONS = { success: 'circle-check', error: 'circle-alert', warning: 'triangle-alert', info: 'info' };

    UI.toast = function (message, type, opts) {
        type = TOAST_ICONS[type] ? type : 'info';
        opts = opts || {};
        if (!toastHost) {
            toastHost = document.createElement('div');
            toastHost.className = 'ui-toasts';
            toastHost.setAttribute('role', 'region');
            toastHost.setAttribute('aria-label', 'Notificações');
            document.body.appendChild(toastHost);
        }
        const el = document.createElement('div');
        el.className = 'ui-toast ui-toast--' + type;
        el.setAttribute('role', type === 'error' ? 'alert' : 'status');
        const ic = icon(TOAST_ICONS[type]);
        ic.className = 'ui-toast__icon';
        const text = document.createElement('div');
        text.textContent = message;
        const close = document.createElement('button');
        close.type = 'button';
        close.className = 'ui-toast__close';
        close.setAttribute('aria-label', 'Fechar');
        close.appendChild(icon('x'));
        el.append(ic, text, close);
        toastHost.appendChild(el);
        UI.icons(el);

        const dismiss = () => {
            if (el.classList.contains('is-leaving')) return;
            el.classList.add('is-leaving');
            el.addEventListener('animationend', () => el.remove(), { once: true });
            setTimeout(() => el.remove(), 400);
        };
        close.addEventListener('click', dismiss);
        const ms = opts.duration || (type === 'error' ? 8000 : 4500);
        let timer = setTimeout(dismiss, ms);
        el.addEventListener('mouseenter', () => clearTimeout(timer));
        el.addEventListener('mouseleave', () => { timer = setTimeout(dismiss, 2000); });
        return dismiss;
    };

    function flashToToasts() {
        document.querySelectorAll('[data-ui-flash]').forEach((box) => {
            box.querySelectorAll('[data-level]').forEach((msg) => {
                const lvl = msg.dataset.level;
                const type = lvl === 'error' || lvl === 'danger' ? 'error' : (lvl === 'success' ? 'success' : (lvl === 'warning' ? 'warning' : 'info'));
                UI.toast(msg.dataset.text || msg.textContent.trim(), type);
            });
            box.remove();
        });
    }

    /* ---------------------------------------------------------- Diálogo de confirmação */
    let dialog = null;

    UI.confirm = function (opts) {
        opts = typeof opts === 'string' ? { text: opts } : (opts || {});
        if (typeof HTMLDialogElement === 'undefined') {
            return Promise.resolve(window.confirm(opts.text || 'Confirmar?'));
        }
        if (!dialog) {
            dialog = document.createElement('dialog');
            dialog.className = 'ui-dialog';
            dialog.innerHTML =
                '<form method="dialog">' +
                '<div class="ui-dialog__body"><div class="ui-dialog__icon"></div><h2></h2><p></p></div>' +
                '<div class="ui-dialog__foot">' +
                '<button class="btn btn-ds-ghost" value="cancel" type="submit">Cancelar</button>' +
                '<button class="btn" value="ok" type="submit" data-ok></button>' +
                '</div></form>';
            document.body.appendChild(dialog);
        }
        const danger = opts.tone !== 'neutral';
        const iconBox = dialog.querySelector('.ui-dialog__icon');
        iconBox.className = 'ui-dialog__icon' + (danger ? '' : ' ui-dialog__icon--neutral');
        iconBox.replaceChildren(icon(danger ? 'triangle-alert' : 'circle-help'));
        dialog.querySelector('h2').textContent = opts.title || 'Tem certeza?';
        dialog.querySelector('p').textContent = opts.text || '';
        const ok = dialog.querySelector('[data-ok]');
        ok.textContent = opts.ok || 'Confirmar';
        ok.className = 'btn ' + (danger ? 'btn-danger' : 'btn-ds');
        UI.icons(dialog);
        return new Promise((resolve) => {
            dialog.returnValue = '';
            dialog.addEventListener('close', () => resolve(dialog.returnValue === 'ok'), { once: true });
            dialog.showModal();
            ok.focus();
        });
    };

    function initConfirm() {
        document.addEventListener('submit', (ev) => {
            const form = ev.target;
            const trigger = ev.submitter && ev.submitter.dataset.confirm !== undefined ? ev.submitter : form;
            const text = trigger.dataset ? trigger.dataset.confirm : undefined;
            if (text === undefined || form.dataset.confirmed === '1') return;
            ev.preventDefault();
            UI.confirm({
                title: trigger.dataset.confirmTitle,
                text: text,
                ok: trigger.dataset.confirmOk,
                tone: trigger.dataset.confirmTone,
            }).then((yes) => {
                if (!yes) return;
                form.dataset.confirmed = '1';
                if (ev.submitter && ev.submitter.name) {
                    const h = document.createElement('input');
                    h.type = 'hidden';
                    h.name = ev.submitter.name;
                    h.value = ev.submitter.value;
                    form.appendChild(h);
                }
                form.requestSubmit ? form.requestSubmit() : form.submit();
            });
        }, true);

        document.addEventListener('click', (ev) => {
            const a = ev.target.closest('a[data-confirm]');
            if (!a) return;
            ev.preventDefault();
            UI.confirm({ title: a.dataset.confirmTitle, text: a.dataset.confirm, ok: a.dataset.confirmOk, tone: a.dataset.confirmTone })
                .then((yes) => { if (yes) window.location.href = a.href; });
        });
    }

    /* ---------------------------------------------------------- Formulários */
    function initForms() {
        document.addEventListener('submit', (ev) => {
            const form = ev.target;
            if (ev.defaultPrevented) return;
            if (form.matches('[data-validate]') && !form.checkValidity()) {
                ev.preventDefault();
                form.classList.add('was-validated');
                const first = form.querySelector(':invalid');
                if (first) {
                    first.focus();
                    UI.toast('Revise os campos destacados.', 'warning');
                }
                return;
            }
            if (form.matches('.js-loading-form')) {
                const btn = ev.submitter || form.querySelector('[type="submit"]');
                setTimeout(() => {
                    form.querySelectorAll('[type="submit"]').forEach((b) => { b.disabled = true; });
                    if (btn) btn.classList.add('is-loading');
                }, 0);
            }
            UI.progress.start();
        });

        // Erros vindos do Django: marca o campo como inválido
        document.querySelectorAll('.errorlist, .text-danger.small').forEach((err) => {
            const box = err.closest('.mb-3, .col, [class*="col-"], .onb__grid > div');
            const field = box && box.querySelector('.form-control, .form-select');
            if (field) field.classList.add('is-invalid');
        });

        document.querySelectorAll('[data-autosubmit]').forEach((el) => {
            el.addEventListener('change', () => el.form && (el.form.requestSubmit ? el.form.requestSubmit() : el.form.submit()));
        });
    }

    function initCounters() {
        document.querySelectorAll('[data-count]').forEach((field) => {
            const max = parseInt(field.dataset.count, 10) || parseInt(field.getAttribute('maxlength'), 10) || 0;
            const out = document.createElement('div');
            out.className = 'ui-field-count';
            out.setAttribute('aria-live', 'polite');
            field.insertAdjacentElement('afterend', out);
            const update = () => {
                const n = field.value.length;
                out.textContent = max ? n + ' / ' + max : String(n);
                out.classList.toggle('is-over', !!max && n > max);
            };
            field.addEventListener('input', update);
            update();
        });
    }

    /* ---------------------------------------------------------- Upload com pré-visualização */
    function previewInto(box, file) {
        if (!box || !file || !file.type.startsWith('image/')) return;
        const url = URL.createObjectURL(file);
        const img = document.createElement('img');
        img.alt = '';
        img.src = url;
        img.onload = () => URL.revokeObjectURL(url);
        box.replaceChildren(img);
    }

    function initUploads() {
        document.querySelectorAll('input[type="file"][accept*="image"]:not([multiple])').forEach((input) => {
            input.addEventListener('change', () => {
                const file = input.files && input.files[0];
                const box = input.closest('.upload-row, .upload-drop, .d-flex, .mb-3')?.querySelector('.preview-box');
                previewInto(box, file);
                if (file) UI.toast('Imagem selecionada: ' + file.name, 'info', { duration: 2500 });
            });
        });

        document.querySelectorAll('input[type="file"][multiple]').forEach((input) => {
            input.addEventListener('change', () => {
                const host = document.getElementById(input.dataset.previewTarget || 'galeriaPreview');
                if (!host) return;
                host.replaceChildren();
                Array.from(input.files || []).forEach((file) => {
                    if (!file.type.startsWith('image/')) return;
                    const fig = document.createElement('div');
                    fig.className = 'gallery-thumb';
                    const img = document.createElement('img');
                    const url = URL.createObjectURL(file);
                    img.src = url;
                    img.alt = file.name;
                    img.onload = () => URL.revokeObjectURL(url);
                    fig.appendChild(img);
                    host.appendChild(fig);
                });
            });
        });

        document.querySelectorAll('[data-dropzone]').forEach((zone) => {
            const input = zone.querySelector('input[type="file"]');
            if (!input) return;
            ['dragenter', 'dragover'].forEach((t) => zone.addEventListener(t, (e) => {
                e.preventDefault();
                zone.classList.add('is-dragover');
            }));
            ['dragleave', 'dragend', 'drop'].forEach((t) => zone.addEventListener(t, (e) => {
                if (t === 'dragleave' && zone.contains(e.relatedTarget)) return;
                zone.classList.remove('is-dragover');
            }));
            zone.addEventListener('drop', (e) => {
                e.preventDefault();
                const files = e.dataTransfer && e.dataTransfer.files;
                if (!files || !files.length) return;
                const dt = new DataTransfer();
                const accept = (input.accept || '').split(',').map((s) => s.trim()).filter(Boolean);
                Array.from(files).forEach((f) => {
                    const ok = !accept.length || accept.some((a) => (a.endsWith('/*') ? f.type.startsWith(a.slice(0, -1)) : f.type === a || f.name.toLowerCase().endsWith(a)));
                    if (ok && (input.multiple || dt.files.length === 0)) dt.items.add(f);
                });
                if (!dt.files.length) {
                    UI.toast('Formato de arquivo não aceito aqui.', 'warning');
                    return;
                }
                input.files = dt.files;
                input.dispatchEvent(new Event('change', { bubbles: true }));
            });
        });
    }

    /* ---------------------------------------------------------- Tabelas: filtro instantâneo */
    function normalize(s) {
        return (s || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '');
    }

    function initTableFilter() {
        document.querySelectorAll('[data-table-filter]').forEach((input) => {
            const table = document.querySelector(input.dataset.tableFilter);
            if (!table) return;
            const rows = Array.from(table.querySelectorAll('tbody tr')).filter((r) => !r.querySelector('.empty-state'));
            const counter = input.dataset.countTarget ? document.querySelector(input.dataset.countTarget) : null;
            let emptyRow = null;
            const run = () => {
                const q = normalize(input.value.trim());
                let shown = 0;
                rows.forEach((r) => {
                    const hit = !q || normalize(r.textContent).includes(q);
                    r.classList.toggle('is-filtered-out', !hit);
                    if (hit) shown += 1;
                });
                if (counter) counter.textContent = shown;
                if (!shown && rows.length) {
                    if (!emptyRow) {
                        emptyRow = document.createElement('tr');
                        const td = document.createElement('td');
                        td.colSpan = table.querySelectorAll('thead th').length || 1;
                        td.className = 'text-center text-muted py-4';
                        emptyRow.appendChild(td);
                    }
                    emptyRow.firstChild.textContent = 'Nada nesta página corresponde a "' + input.value.trim() + '". Pressione Enter para buscar em tudo.';
                    table.querySelector('tbody').appendChild(emptyRow);
                } else if (emptyRow) {
                    emptyRow.remove();
                }
            };
            input.addEventListener('input', run);
        });
    }

    /* ---------------------------------------------------------- Copiar */
    function initCopy() {
        document.addEventListener('click', (ev) => {
            const btn = ev.target.closest('[data-copy]');
            if (!btn) return;
            ev.preventDefault();
            const text = btn.dataset.copy;
            const done = () => UI.toast('Copiado para a área de transferência.', 'success', { duration: 2200 });
            if (navigator.clipboard && window.isSecureContext) {
                navigator.clipboard.writeText(text).then(done, () => UI.toast('Não foi possível copiar.', 'error'));
            } else {
                const ta = document.createElement('textarea');
                ta.value = text;
                document.body.appendChild(ta);
                ta.select();
                try { document.execCommand('copy'); done(); } catch (e) { UI.toast('Não foi possível copiar.', 'error'); }
                ta.remove();
            }
        });
    }

    /* ---------------------------------------------------------- Barra de progresso de navegação */
    UI.progress = (function () {
        let bar = null;
        let timer = null;
        return {
            start() {
                if (!bar) {
                    bar = document.createElement('div');
                    bar.className = 'ui-progress-bar';
                    document.body.appendChild(bar);
                }
                bar.style.opacity = '1';
                bar.style.width = '18%';
                clearTimeout(timer);
                timer = setTimeout(() => { bar.style.width = '72%'; }, 160);
            },
            done() {
                if (!bar) return;
                bar.style.width = '100%';
                setTimeout(() => { bar.style.opacity = '0'; bar.style.width = '0'; }, 250);
            },
        };
    })();

    function initNavProgress() {
        document.addEventListener('click', (ev) => {
            const a = ev.target.closest('a[href]');
            if (!a || ev.defaultPrevented || ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.button !== 0) return;
            if (a.target === '_blank' || a.hasAttribute('download') || a.dataset.confirm !== undefined) return;
            const url = new URL(a.href, location.href);
            if (url.origin !== location.origin || url.hash && url.pathname === location.pathname) return;
            UI.progress.start();
        });
        window.addEventListener('pageshow', () => UI.progress.done());
    }

    /* ---------------------------------------------------------- Fetch com CSRF */
    UI.csrf = function () {
        const m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
        const input = document.querySelector('input[name="csrfmiddlewaretoken"]');
        return (m && decodeURIComponent(m[1])) || (input && input.value) || '';
    };

    UI.fetchJSON = function (url, opts) {
        opts = opts || {};
        const headers = Object.assign({ 'X-Requested-With': 'XMLHttpRequest', Accept: 'application/json' }, opts.headers || {});
        if (opts.method && opts.method.toUpperCase() !== 'GET') headers['X-CSRFToken'] = UI.csrf();
        return fetch(url, Object.assign({}, opts, { headers, credentials: 'same-origin' })).then((r) => {
            if (!r.ok) throw new Error('HTTP ' + r.status);
            return r.json();
        });
    };

    /* ---------------------------------------------------------- Números animados */
    function initCountUp() {
        if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
        document.querySelectorAll('[data-countup]').forEach((el) => {
            const target = parseFloat(el.dataset.countup);
            if (!isFinite(target) || target <= 0) return;
            const decimals = parseInt(el.dataset.decimals || '0', 10);
            const fmt = new Intl.NumberFormat('pt-BR', { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
            const final = el.textContent;
            const t0 = performance.now();
            const dur = 700;
            const step = (t) => {
                const p = Math.min(1, (t - t0) / dur);
                const eased = 1 - Math.pow(1 - p, 3);
                el.textContent = (el.dataset.prefix || '') + fmt.format(target * eased);
                if (p < 1) requestAnimationFrame(step);
                else el.textContent = final;
            };
            requestAnimationFrame(step);
        });
    }

    /* ---------------------------------------------------------- Início */
    function boot() {
        UI.icons();
        flashToToasts();
        initConfirm();
        initForms();
        initCounters();
        initUploads();
        initTableFilter();
        initCopy();
        initNavProgress();
        initCountUp();
    }

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
    else boot();
})();
