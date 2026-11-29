/* PortalUP — painéis (cliente e Master).
 * Sidebar recolhível, menu móvel, paleta de comandos (Ctrl/⌘ + K)
 * e gráficos Chart.js alimentados por JSON gerado no servidor.
 * Depende de ui.js.
 */
(function () {
    'use strict';

    const UI = window.UI || {};
    const shell = document.getElementById('appShell');
    const KEY = 'app-sidebar-collapsed';
    const desktop = window.matchMedia('(min-width: 992px)');

    /* ---------------------------------------------------------- Sidebar */
    function readCollapsed() {
        try { return localStorage.getItem(KEY) === '1'; } catch (e) { return false; }
    }
    function saveCollapsed(v) {
        try { localStorage.setItem(KEY, v ? '1' : '0'); } catch (e) { /* armazenamento indisponível */ }
    }

    if (shell && readCollapsed() && desktop.matches) shell.classList.add('is-collapsed');

    const toggle = document.getElementById('appNavToggle');
    const collapse = document.getElementById('appSidebarCollapse');

    function setNavOpen(open) {
        if (!shell) return;
        shell.classList.toggle('nav-open', open);
        if (toggle) toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
        document.body.style.overflow = open ? 'hidden' : '';
    }

    toggle?.addEventListener('click', () => setNavOpen(!shell.classList.contains('nav-open')));
    document.getElementById('appNavBackdrop')?.addEventListener('click', () => setNavOpen(false));
    collapse?.addEventListener('click', () => {
        if (!shell) return;
        shell.classList.toggle('is-collapsed');
        const c = shell.classList.contains('is-collapsed');
        collapse.setAttribute('aria-label', c ? 'Expandir menu' : 'Recolher menu');
        saveCollapsed(c);
    });
    desktop.addEventListener?.('change', (e) => { if (e.matches) setNavOpen(false); });

    // Na sidebar recolhida, o nome do item aparece como dica
    document.querySelectorAll('.app-nav a').forEach((a) => {
        const label = a.querySelector('span')?.textContent.trim();
        if (label && !a.title) a.title = label;
    });

    /* ---------------------------------------------------------- Paleta de comandos */
    function collectCommands() {
        const items = [];
        let group = 'Navegação';
        document.querySelectorAll('.app-nav > *').forEach((el) => {
            if (el.classList.contains('nav-label')) { group = el.textContent.trim(); return; }
            const links = el.matches('a') ? [el] : Array.from(el.querySelectorAll('a'));
            links.forEach((a) => {
                const label = a.querySelector('span')?.textContent.trim() || a.textContent.trim();
                const ic = a.querySelector('svg, [data-lucide]');
                items.push({ label, href: a.href, group, icon: ic ? (ic.getAttribute('data-lucide') || ic.dataset.icon || '') : '', blank: a.target === '_blank' });
            });
        });
        document.querySelectorAll('[data-command]').forEach((a) => {
            items.push({ label: a.dataset.command, href: a.href, group: 'Ações', icon: a.dataset.commandIcon || 'zap', blank: a.target === '_blank' });
        });
        const seen = new Set();
        return items.filter((i) => i.href && !seen.has(i.label + i.href) && seen.add(i.label + i.href));
    }

    function normalize(s) {
        return (s || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '');
    }

    let palette = null;
    function openPalette() {
        if (typeof HTMLDialogElement === 'undefined') return;
        const commands = collectCommands();
        const searchUrl = document.body.dataset.searchUrl || '';
        if (!palette) {
            palette = document.createElement('dialog');
            palette.className = 'cmdk';
            palette.setAttribute('aria-label', 'Paleta de comandos');
            palette.innerHTML =
                '<div class="cmdk__input"><i data-lucide="search"></i>' +
                '<input type="text" placeholder="Buscar páginas e ações…" aria-label="Buscar" autocomplete="off"><kbd>Esc</kbd></div>' +
                '<ul class="cmdk__list" role="listbox"></ul>' +
                '<div class="cmdk__foot"><span><kbd>↑</kbd> <kbd>↓</kbd> navegar</span><span><kbd>Enter</kbd> abrir</span></div>';
            document.body.appendChild(palette);
            palette.addEventListener('click', (e) => { if (e.target === palette) palette.close(); });
        }
        const input = palette.querySelector('input');
        const list = palette.querySelector('.cmdk__list');
        let active = 0;
        let visible = [];

        const render = () => {
            const q = normalize(input.value.trim());
            visible = commands.filter((c) => !q || normalize(c.label + ' ' + c.group).includes(q));
            if (q && searchUrl) {
                visible.push({ label: 'Buscar "' + input.value.trim() + '"', href: searchUrl + '?q=' + encodeURIComponent(input.value.trim()), group: 'Busca', icon: 'search' });
            }
            active = Math.min(active, Math.max(visible.length - 1, 0));
            list.replaceChildren();
            if (!visible.length) {
                const li = document.createElement('li');
                li.className = 'cmdk__empty';
                li.textContent = 'Nenhum resultado.';
                list.appendChild(li);
                return;
            }
            let lastGroup = '';
            visible.forEach((c, idx) => {
                if (c.group !== lastGroup) {
                    const g = document.createElement('li');
                    g.className = 'cmdk__group';
                    g.textContent = c.group;
                    list.appendChild(g);
                    lastGroup = c.group;
                }
                const li = document.createElement('li');
                li.className = 'cmdk__item' + (idx === active ? ' is-active' : '');
                li.setAttribute('role', 'option');
                const a = document.createElement('a');
                a.href = c.href;
                if (c.blank) { a.target = '_blank'; a.rel = 'noopener'; }
                const i = document.createElement('i');
                i.setAttribute('data-lucide', c.icon || 'arrow-right');
                const span = document.createElement('span');
                span.textContent = c.label;
                a.append(i, span);
                a.addEventListener('mousemove', () => { if (active !== idx) { active = idx; highlight(); } });
                li.appendChild(a);
                list.appendChild(li);
            });
            UI.icons && UI.icons(list);
        };
        const highlight = () => {
            list.querySelectorAll('.cmdk__item').forEach((li, idx) => li.classList.toggle('is-active', idx === active));
            list.querySelectorAll('.cmdk__item')[active]?.scrollIntoView({ block: 'nearest' });
        };

        input.value = '';
        input.oninput = () => { active = 0; render(); };
        input.onkeydown = (e) => {
            if (e.key === 'ArrowDown') { e.preventDefault(); active = Math.min(active + 1, visible.length - 1); highlight(); }
            else if (e.key === 'ArrowUp') { e.preventDefault(); active = Math.max(active - 1, 0); highlight(); }
            else if (e.key === 'Enter') {
                e.preventDefault();
                const link = list.querySelectorAll('.cmdk__item a')[active];
                if (link) link.click();
            }
        };
        render();
        UI.icons && UI.icons(palette);
        palette.showModal();
        input.focus();
    }

    document.querySelectorAll('[data-open-palette]').forEach((b) => b.addEventListener('click', openPalette));
    document.addEventListener('keydown', (e) => {
        if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
            e.preventDefault();
            if (palette && palette.open) palette.close();
            else openPalette();
            return;
        }
        if (e.key === '/' && !e.target.closest('input, textarea, select, [contenteditable="true"]')) {
            const s = document.querySelector('[data-hotkey-search]');
            if (s) { e.preventDefault(); s.focus(); }
        }
        if (e.key === 'Escape' && shell?.classList.contains('nav-open')) setNavOpen(false);
    });

    /* ---------------------------------------------------------- Tema claro/escuro (Master) */
    const THEME_KEY = 'portalup-master-theme';
    const themeBtn = document.querySelector('[data-theme-toggle]');
    function applyTheme(t) {
        const root = document.documentElement;
        root.setAttribute('data-theme', t);
        root.setAttribute('data-bs-theme', t);
        if (themeBtn) {
            themeBtn.setAttribute('aria-label', t === 'dark' ? 'Usar modo claro' : 'Usar modo escuro');
            themeBtn.setAttribute('aria-pressed', t === 'dark' ? 'true' : 'false');
        }
        document.dispatchEvent(new CustomEvent('app:themechange', { detail: t }));
    }
    if (themeBtn) {
        const atual = document.documentElement.getAttribute('data-theme') === 'dark';
        themeBtn.setAttribute('aria-pressed', atual ? 'true' : 'false');
        themeBtn.setAttribute('aria-label', atual ? 'Usar modo claro' : 'Usar modo escuro');
    }
    themeBtn?.addEventListener('click', () => {
        const next = document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
        try { localStorage.setItem(THEME_KEY, next); } catch (e) { /* sem armazenamento */ }
        applyTheme(next);
    });

    /* ---------------------------------------------------------- Gráficos */
    let css = getComputedStyle(document.documentElement);
    const token = (name, fallback) => (css.getPropertyValue(name) || '').trim() || fallback;
    const PALETTE = ['#0f766e', '#0ea5e9', '#f59e0b', '#8b5cf6', '#ef4444', '#64748b', '#10b981', '#0f172a'];
    const charts = [];

    function baseOptions(kind, money, horizontal) {
        const grid = token('--ui-border', '#e6e7eb');
        const muted = token('--ui-muted', '#6b7180');
        const fmt = new Intl.NumberFormat('pt-BR', money ? { style: 'currency', currency: 'BRL' } : {});
        const opts = {
            responsive: true,
            maintainAspectRatio: false,
            animation: { duration: 650, easing: 'easeOutCubic' },
            interaction: { mode: 'index', intersect: false },
            plugins: {
                legend: { display: kind === 'doughnut', position: 'bottom', labels: { boxWidth: 8, boxHeight: 8, usePointStyle: true, pointStyle: 'rectRounded', color: muted, font: { size: 12 } } },
                tooltip: {
                    backgroundColor: '#0b0d12',
                    padding: 10,
                    cornerRadius: 8,
                    titleFont: { weight: '600' },
                    callbacks: { label: (ctx) => ' ' + (ctx.dataset.label ? ctx.dataset.label + ': ' : (ctx.label ? ctx.label + ': ' : '')) + fmt.format(ctx.parsed.y ?? ctx.parsed) },
                },
            },
        };
        if (kind !== 'doughnut') {
            const cat = { grid: { display: false }, border: { display: false }, ticks: { color: muted, font: { size: 11 }, maxRotation: 0, autoSkipPadding: 12 } };
            const val = { beginAtZero: true, grid: { color: grid }, border: { display: false }, ticks: { color: muted, font: { size: 11 }, precision: 0, callback: (v) => fmt.format(v) } };
            if (horizontal) {
                opts.indexAxis = 'y';
                cat.ticks.autoSkip = false;
                opts.scales = { x: val, y: cat };
                opts.interaction = { mode: 'nearest', axis: 'y', intersect: false };
                opts.plugins.tooltip.callbacks.label = (ctx) => ' ' + fmt.format(ctx.parsed.x);
            } else {
                opts.scales = { x: cat, y: val };
            }
        } else {
            opts.cutout = '68%';
            opts.plugins.tooltip.callbacks.label = (ctx) => ' ' + ctx.label + ': ' + fmt.format(ctx.parsed);
        }
        return opts;
    }

    function initCharts() {
        const nodes = document.querySelectorAll('canvas[data-chart]');
        if (!nodes.length || !window.Chart) return;
        css = getComputedStyle(document.documentElement);
        while (charts.length) charts.pop().destroy();
        Chart.defaults.font.family = token('--ui-font', 'Inter, system-ui, sans-serif');
        const surface = token('--ui-surface', '#fff');
        nodes.forEach((canvas) => {
            const src = document.getElementById(canvas.dataset.chart);
            if (!src) return;
            let data;
            try { data = JSON.parse(src.textContent); } catch (e) { return; }
            const kind = canvas.dataset.kind || 'line';
            const money = canvas.dataset.money === '1';
            const horizontal = canvas.dataset.horizontal === '1';
            const accent = token('--ui-accent', PALETTE[0]);
            const datasets = (data.series || []).map((s, i) => {
                const color = s.color || (i === 0 ? accent : PALETTE[i % PALETTE.length]);
                if (kind === 'doughnut') {
                    return { label: s.label, data: s.data, backgroundColor: s.colors || PALETTE, borderWidth: 2, borderColor: surface, hoverOffset: 4 };
                }
                if (kind === 'bar') {
                    return { label: s.label, data: s.data, backgroundColor: color, borderRadius: 4, maxBarThickness: horizontal ? 16 : 28 };
                }
                const ctx = canvas.getContext('2d');
                const grad = ctx.createLinearGradient(0, 0, 0, canvas.parentElement.clientHeight || 260);
                grad.addColorStop(0, color + '33');
                grad.addColorStop(1, color + '00');
                return {
                    label: s.label, data: s.data, borderColor: color, backgroundColor: i === 0 ? grad : 'transparent',
                    fill: i === 0, tension: 0.35, borderWidth: 2, pointRadius: 0, pointHoverRadius: 4, pointHoverBackgroundColor: color,
                };
            });
            const options = baseOptions(kind, money, horizontal);
            if (datasets.length > 1 && kind !== 'doughnut') options.plugins.legend.display = true;
            if (options.plugins.legend.display) options.plugins.legend.position = kind === 'doughnut' ? 'bottom' : 'top';
            if (kind !== 'doughnut' && options.plugins.legend.display) options.plugins.legend.align = 'end';
            charts.push(new Chart(canvas, { type: kind, data: { labels: data.labels || [], datasets }, options }));
        });
    }

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', initCharts);
    else initCharts();
    document.addEventListener('app:themechange', initCharts);
})();
