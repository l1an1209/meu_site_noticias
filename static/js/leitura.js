/* Mede, sem cookie, quanto tempo a pessoa ficou lendo e se chegou ao fim do texto.
   Envia uma única vez, quando a aba é fechada ou escondida. Nada que identifique o leitor. */
(function () {
    'use strict';
    var corpo = document.querySelector('.article-body');
    var cfg = document.getElementById('leitura-cfg');
    if (!corpo || !cfg || !navigator.sendBeacon) { return; }
    var url = cfg.getAttribute('data-url');
    var noticia = parseInt(cfg.getAttribute('data-noticia'), 10);
    if (!url || !noticia) { return; }

    var ativo = 0;
    var desde = document.hidden ? null : Date.now();
    var fim = false;
    var enviado = false;

    function marcarFim() {
        if (fim) { return; }
        var r = corpo.getBoundingClientRect();
        if (r.bottom <= window.innerHeight * 1.1) { fim = true; }
    }
    window.addEventListener('scroll', marcarFim, { passive: true });
    marcarFim();

    function enviar() {
        if (enviado) { return; }
        if (desde) { ativo += Date.now() - desde; desde = null; }
        var s = Math.round(ativo / 1000);
        if (s < 3) { return; }
        enviado = true;
        try {
            navigator.sendBeacon(url, new Blob([JSON.stringify({ n: noticia, s: s, f: fim })], { type: 'text/plain' }));
        } catch (e) { enviado = false; }
    }

    document.addEventListener('visibilitychange', function () {
        if (document.hidden) { enviar(); } else if (!enviado) { desde = Date.now(); }
    });
    window.addEventListener('pagehide', enviar);
})();
