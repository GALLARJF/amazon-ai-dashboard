/* Alta por invitación (ONBOARDING-004). El token vive solo en el fragmento de la URL: se lee, se BORRA del historial/URL de inmediato
   y se envía en el cuerpo de un POST (nunca en la ruta, ni en cabeceras de referencia, ni en servicios externos). Solo guarda la credencial privada de reanudación (alta interrumpida) y la borra al activarse. */
(function () {
  const $ = (id) => document.getElementById(id);
  let enroll = null;
  const msg = (t) => { $('msg').textContent = t || ''; };
  const show = (n) => { for (let i = 0; i < 4; i++) $('s' + i).hidden = i !== n; };
  async function post(path, body) {
    try {
      const r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, credentials: 'omit', cache: 'no-store', body: JSON.stringify(body) });
      let j = {}; try { j = await r.json(); } catch (e) { /* sin cuerpo */ }
      return { ok: r.ok, j };
    } catch (e) { return { ok: false, j: { error: 'servidor no disponible' } }; }
  }
  async function init() {
    let tok = (location.hash || '').replace(/^#/, '');
    try { history.replaceState(null, '', location.pathname); } catch (e) { /* sin historial */ }   // quita el token de la URL antes de cualquier otra cosa
    if (!tok) { show(-1); msg('Falta la invitación. Abre el enlace completo que te enviaron.'); return; }
    let res = null; try { res = localStorage.getItem('aht_alta_res'); } catch (e) { /* sin almacenamiento: no podrá reanudar */ }   // credencial privada de ESTE dispositivo (el servidor solo guarda su hash)
    const r = await post('/api/alta/canjear', { token: tok, resume: res }); tok = null;
    if (r.ok && r.j.resume) { try { localStorage.setItem('aht_alta_res', r.j.resume); } catch (e) { /* sin almacenamiento */ } }
    if (!r.ok) { show(-1); msg(r.j.error || 'Invitación no válida o caducada. Pide una nueva.'); return; }
    enroll = r.j.enroll; $('who').textContent = r.j.username; show(1);
    if (r.j.resumed) { const n = $('resume'); if (n) n.hidden = false; }   // 013: alta retomada con el mismo enlace; hay que volver a elegir contraseña y escanear un QR nuevo
  }
  $('b1').onclick = async () => {
    msg('');
    if ($('pw').value !== $('pw2').value) return msg('Las contraseñas no coinciden.');
    const r = await post('/api/alta/contrasena', { enroll, password: $('pw').value });
    $('pw').value = ''; $('pw2').value = '';
    if (!r.ok) return msg(r.j.error || 'No se pudo continuar.');
    $('qr').innerHTML = r.j.qr_svg; $('man').textContent = r.j.clave_manual; $('openapp').href = r.j.otpauth_uri || '#'; show(2);
  };
  $('b2').onclick = async () => {
    msg('');
    const r = await post('/api/alta/confirmar', { enroll, code: $('code').value.trim() });
    if (!r.ok) return msg(r.j.error || 'Código incorrecto.');
    $('qr').innerHTML = ''; $('man').textContent = ''; $('openapp').removeAttribute('href'); $('code').value = ''; enroll = null; try { localStorage.removeItem('aht_alta_res'); } catch (e) { /* nada */ } show(3);
  };
  init();
})();
