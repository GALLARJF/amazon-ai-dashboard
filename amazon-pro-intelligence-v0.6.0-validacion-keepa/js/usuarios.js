/* Panel de usuarios (ONBOARDING-004). Solo administrador: invitaciones individuales, estado, suspensión, sesiones, recuperación y auditoría de identidad.
   Nunca muestra contraseñas ni semillas TOTP. El enlace de invitación se enseña UNA vez en pantalla; no se guarda en el navegador. Sin almacenamiento local. */
(function (root) {
  const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  let csrf = null, role = null, user = null, note = '', link = '';
  async function call(method, path, body) {
    const h = {}; if (body !== undefined) h['Content-Type'] = 'application/json'; if (method === 'POST' && csrf) h['X-CSRF-Token'] = csrf;
    try { const r = await fetch(path, { method, headers: h, credentials: 'same-origin', cache: 'no-store', body: body !== undefined ? JSON.stringify(body) : undefined }); let j = {}; try { j = await r.json(); } catch (e) { /* vacío */ } return { ok: r.ok, status: r.status, j }; }
    catch (e) { return { ok: false, status: 0, j: { error: 'servidor no disponible' } }; }
  }
  const el = () => document.getElementById('usuariosRoot');
  async function render() {
    const me = await call('GET', '/api/me'); const box = el(); if (!box) return;
    if (!me.j.user) { box.innerHTML = '<article class="card"><h3>Usuarios</h3><p>Inicia sesión.</p></article>'; return; }
    csrf = me.j.csrf; role = me.j.role; user = me.j.user;
    let html = `<article class="card c-cyan"><h3>Mi contraseña <small>${esc(user)} · ${esc(role)}</small></h3>
      <div class="f"><input id="uCur" type="password" autocomplete="current-password" placeholder="Contraseña actual"> <input id="uOtp" inputmode="numeric" maxlength="6" placeholder="Código TOTP"> <input id="uNew" type="password" autocomplete="new-password" placeholder="Contraseña nueva (mín. 12)"> <button class="btn" data-a="pw">Cambiar</button></div>
      <p class="muted">Al cambiarla se cierran todas tus sesiones. Nadie (ni el administrador) puede ver ni recuperar tu contraseña.</p><div id="uMsg" role="status">${esc(note)}</div></article>`;
    if (role === 'admin') html += await adminHtml();
    box.innerHTML = html;
    box.querySelectorAll('button,input,select').forEach((x) => x.classList.add('ro-ok'));   // ONBOARDING-011: en staging el guardián de solo lectura (ro.js) desactivaba «Crear invitación»/«Confirmar»; las rutas de identidad sí están permitidas en el servidor
  }
  async function adminHtml() {
    const [u, i, a] = await Promise.all([call('GET', '/api/admin/usuarios'), call('GET', '/api/admin/invitaciones'), call('GET', '/api/admin/auditoria')]);
    if (!u.ok) return `<article class="card"><p>${esc(u.j.error || 'sin acceso')}</p></article>`;
    const ts = (x) => x ? new Date(x * 1000).toLocaleString() : '—';
    const rows = u.j.users.map((x) => `<tr><td><b>${esc(x.username)}</b></td><td>${esc(x.role)}</td><td>${x.active ? 'activo' : '<b>suspendido</b>'}</td><td>${x.mfa ? 'sí' : 'NO'}</td><td>${esc(x.origin)}</td><td>${esc(x.last_login || '—')}</td>
      <td>${x.username === user ? '' : `<button class="btn ghost sm" data-a="${x.active ? 'susp' : 'react'}" data-u="${esc(x.username)}">${x.active ? 'Suspender' : 'Reactivar'}</button> <button class="btn ghost sm" data-a="ses" data-u="${esc(x.username)}">Cerrar sesiones</button> ${x.role === 'admin' ? '' : `<button class="btn ghost sm" data-a="rec" data-u="${esc(x.username)}">Recuperar acceso</button>`}`}</td></tr>`).join('');
    const inv = (i.j.invitations || []).map((x) => `<tr><td>${esc(x.username)}</td><td>${esc(x.role)}</td><td>${esc(x.kind)}</td><td>${esc(({ pendiente: 'pendiente (sin canjear)', en_curso: x.interrumpida ? 'canjeada · alta interrumpida (reanuda solo el mismo dispositivo; si se perdió, Reemitir)' : 'canjeada · alta en curso', consumida: 'activada', expirada: 'expirada', revocada: 'revocada', bloqueada: 'bloqueada' })[x.state] || x.state)}</td><td>${ts(x.expires_at)}</td><td>${x.state === 'pendiente' || x.state === 'en_curso' ? `<button class="btn ghost sm" data-a="revinv" data-id="${x.id}">Revocar</button>` : ''}${x.state !== 'consumida' ? `<button class="btn ghost sm" data-a="reeinv" data-id="${x.id}">Reemitir</button>` : ''}</td></tr>`).join('');
    const aud = (a.j.audit || []).slice(0, 60).map((x) => `<tr><td>${esc(x.ts)}</td><td>${esc(x.actor)}</td><td>${esc(x.action)}</td></tr>`).join('');
    const VV = (window.V03 && window.V03.V) || {}, ctxAcc = (VV.accounts || []).length ? `<article class="card c-green"><h3>Contexto de cuenta <small>administración · el dashboard muestra el alcance activo</small></h3><div class="f"><label>Cuenta activa <select id="acSel" aria-label="Cuenta activa (administración)">${VV.accounts.map((a) => `<option value="${esc(a.id)}" ${a.id === VV.account ? 'selected' : ''}>${esc(a.name)} · ${esc(a.legal_entity)} · ${esc((a.marketplaces || []).join(','))}</option>`).join('')}</select></label></div></article>` : '';
    return `${ctxAcc}<article class="card c-amber"><h3>Reautenticación <small>necesaria para operar (válida 5 min)</small></h3>
      <div class="f"><input id="rPw" type="password" autocomplete="current-password" placeholder="Tu contraseña de administrador"> <input id="rOtp" inputmode="numeric" maxlength="6" placeholder="Código TOTP nuevo"> <button class="btn" data-a="reauth">Confirmar</button></div></article>
      <article class="card c-cyan"><h3>Invitar a un usuario</h3>
      <div class="f"><input id="iUser" placeholder="usuario (p. ej. nombre_apellido)"> <select id="iRole">${(u.j.roles || []).map((r) => `<option value="${esc(r)}">${esc(r)}</option>`).join('')}</select> <input id="iTtl" type="number" min="1" max="336" value="72" title="Horas de validez"> <button class="btn" data-a="inv">Crear invitación</button></div>
      ${link ? `<div class="f warn"><b>Enlace de un solo uso (se muestra UNA vez):</b><br><code id="lnk" style="word-break:break-all">${esc(link)}</code><br><button class="btn ghost sm" data-a="copy">Copiar</button> <button class="btn ghost sm" data-a="hide">Ocultar</button></div>` : ''}
      <div id="aMsg" role="status">${esc(note)}</div></article>
      <article class="card"><h3>Usuarios</h3><table class="tbl"><tr><th>Usuario</th><th>Perfil</th><th>Estado</th><th>MFA</th><th>Origen</th><th>Último acceso</th><th></th></tr>${rows}</table></article>
      <article class="card"><h3>Invitaciones</h3><table class="tbl"><tr><th>Usuario</th><th>Perfil</th><th>Tipo</th><th>Estado</th><th>Caduca</th><th></th></tr>${inv}</table></article>
      <article class="card"><h3>Auditoría de acceso <small>últimos eventos de identidad (sin secretos)</small></h3><table class="tbl"><tr><th>Fecha</th><th>Actor</th><th>Acción</th></tr>${aud}</table></article>`;
  }
  const val = (id) => { const x = document.getElementById(id); return x ? x.value : ''; };
  async function act(b) {
    const a = b.dataset.a; let r;
    if (a === 'pw') { r = await call('POST', '/api/me/password', { current: val('uCur'), otp: val('uOtp'), new: val('uNew') }); note = r.ok ? 'Contraseña cambiada. Inicia sesión de nuevo.' : (r.j.error || 'error'); if (r.ok) { setTimeout(() => location.reload(), 1500); } return paint(); }
    if (a === 'reauth') { r = await call('POST', '/api/admin/reauth', { password: val('rPw'), otp: val('rOtp') }); note = r.ok ? 'Reautenticado (5 min).' : (r.j.error || 'error'); return paint(); }
    if (a === 'copy') { try { await navigator.clipboard.writeText(link); note = 'Copiado.'; } catch (e) { note = 'Copia manual el enlace.'; } return paint(); }
    if (a === 'hide') { link = ''; note = ''; return paint(); }
    const map = { inv: ['/api/admin/invitar', () => ({ username: val('iUser'), role: val('iRole'), ttl_hours: Number(val('iTtl')) })], revinv: ['/api/admin/invitacion/revocar', () => ({ id: Number(b.dataset.id) })], reeinv: ['/api/admin/invitacion/reemitir', () => ({ id: Number(b.dataset.id) })],
      susp: ['/api/admin/usuario/suspender', () => ({ username: b.dataset.u })], react: ['/api/admin/usuario/reactivar', () => ({ username: b.dataset.u })],
      ses: ['/api/admin/usuario/sesiones', () => ({ username: b.dataset.u })], rec: ['/api/admin/usuario/recuperar', () => ({ username: b.dataset.u })] };
    const m = map[a]; if (!m) return;
    r = await call('POST', m[0], m[1]()); note = r.ok ? 'Hecho.' : (r.j.reauth ? 'Reautentícate arriba (contraseña + código nuevo).' : (r.j.error || 'error'));
    if (r.ok && r.j.enlace) link = r.j.enlace;
    return paint();
  }
  async function paint() { await render(); }
  document.addEventListener('click', (e) => {
    const t = e.target.closest('#tabs button[data-tab="usuarios"]'); if (t) { note = ''; link = ''; render(); return; }
    const b = e.target.closest('#usuariosRoot [data-a]'); if (b) act(b);
  });
  root.UsuariosUI = { render };
})(window);
