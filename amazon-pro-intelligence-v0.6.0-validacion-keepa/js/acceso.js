/* Pantalla de acceso (ONBOARDING-010): único script servido sin sesión. No contiene datos ni lógica de negocio. Cookie HttpOnly emitida por el servidor; nada se guarda en el navegador. */
(function () {
  const $ = (s) => document.querySelector(s);
  $('#lg').addEventListener('submit', async (e) => {
    e.preventDefault(); const err = $('#err'); err.textContent = ''; const go = $('#go'); go.disabled = true;
    try {
      const r = await fetch('/api/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, credentials: 'same-origin', body: JSON.stringify({ username: $('#u').value.trim(), password: $('#p').value, otp: $('#o').value.trim() }) });
      if (r.ok) { $('#p').value = ''; $('#o').value = ''; location.replace('/'); return; }
      let m = ''; try { m = (await r.json()).error || ''; } catch (x) { /* sin cuerpo */ }
      err.textContent = r.status === 429 ? 'Demasiados intentos. Espera un minuto.' : (m || 'No se pudo entrar. Revisa usuario, contraseña y código.');
    } catch (x) { err.textContent = 'Servidor no disponible. Inténtalo de nuevo.'; }
    go.disabled = false;
  });
  window.addEventListener('pageshow', (ev) => { if (ev.persisted) location.reload(); });
})();
