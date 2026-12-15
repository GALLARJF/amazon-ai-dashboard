# Icono corporativo AHT PRO (AHT-PRO-ICON-001) — borrador, sin desplegar

- Origen: PNG exacto 1254×1254 entregado por José el 14/12/2026 (fondo azul petróleo oscuro, AHT blanco, gráfico ascendente cian, PRO cian). El original no se publica en el repositorio; solo los derivados.
- Derivados (`assets/icons/`, generados con `tools/generar_iconos_aht_pro.py <original.png>`): `icon-192.png`, `icon-512.png` (esquinas redondeadas transparentes), `icon-maskable-512.png` (opaco a sangre, contenido dentro del círculo seguro del 40 %), `apple-touch-icon.png` (180), `favicon-32.png`, `favicon.ico` (16/32/48) y `manifest.webmanifest`.
- Servicio: lista cerrada `ICONOS` en `server.py` (ninguna ruta se construye a partir de la petición); públicos, sin datos, mismos controles de Host/Origin/HTTPS que el resto. `/favicon.ico` deja de devolver 204.
- CSP: único cambio, `manifest-src 'self'`.
- Manifest mínimo: sin service worker, sin caché offline, sin datos autenticados; `start_url` y `scope` «/».
- Pruebas: `tests/icono_aht_pro_test.py` (29) + regresión de perímetro, RBAC/MFA, SP-API, viewer y arranque.
- Pendiente (decisión de José): fusión y despliegue en Frankfurt; instalación en móvil/escritorio se verifica tras el despliegue.
