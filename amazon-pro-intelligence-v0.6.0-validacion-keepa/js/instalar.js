/* AHT-PRO-ICON-002 · botón «Instalar Amazon PRO» (aplicación web instalable). Sin service worker, sin caché offline, sin almacenamiento, sin red: solo el evento
   beforeinstallprompt del navegador (con confirmación del usuario) y una guía para los navegadores que no lo ofrecen. No promete instalación automática. */
(function () {
  'use strict';
  var box = document.getElementById('instalarBox'); if (!box) return;
  var diferido = null;
  var standalone = (window.matchMedia && window.matchMedia('(display-mode: standalone)').matches) || window.navigator.standalone === true;
  if (standalone) return;   // ya abierta como aplicación: nada que ofrecer
  var ua = navigator.userAgent || '';
  var ios = /iphone|ipad|ipod/i.test(ua) || (/macintosh/i.test(ua) && navigator.maxTouchPoints > 1);
  var GUIA = '<h3>Instalar Amazon PRO Intelligence Global</h3>' +
    '<p><b>Windows (Chrome o Edge):</b> menú ⋮ → «Instalar Amazon PRO Intelligence Global» (o «Guardar y compartir → Crear acceso directo» marcando «Abrir como ventana»).</p>' +
    '<p><b>Android (Chrome):</b> menú ⋮ → «Instalar aplicación» o «Añadir a pantalla de inicio».</p>' +
    '<p><b>iPhone / iPad (Safari):</b> botón Compartir → «Añadir a pantalla de inicio».</p>' +
    '<p style="color:var(--muted,#8aa)">No todos los navegadores permiten instalar; si el suyo no lo ofrece, use un acceso directo o los favoritos. La aplicación no guarda datos sin conexión y siempre exige iniciar sesión con su segundo factor.</p>';
  function abrirGuia() {
    var A = window.APP;
    if (A && typeof A.openModal === 'function') A.openModal(GUIA);
  }
  function boton(texto, fn, id) {
    var b = document.createElement('button'); b.type = 'button'; b.className = 'btn'; b.id = id; b.textContent = texto; b.addEventListener('click', fn); return b;
  }
  var guia = boton('Cómo instalar', abrirGuia, 'instalarGuia'); guia.style.marginRight = '6px'; box.appendChild(guia);
  window.addEventListener('beforeinstallprompt', function (e) {
    e.preventDefault(); diferido = e;
    if (document.getElementById('instalarGo')) return;
    var go = boton('Instalar Amazon PRO', function () {
      if (!diferido) return abrirGuia();
      var ev = diferido; diferido = null; go.remove();
      ev.prompt();   // el navegador pide confirmación al usuario; nunca se instala sin ella
    }, 'instalarGo');
    box.insertBefore(go, box.firstChild);
  });
  window.addEventListener('appinstalled', function () { box.textContent = ''; });
})();
