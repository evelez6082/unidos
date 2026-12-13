# Unidos · Dónde donar en Manabí

Directorio de centros de acopio verificado por teléfono, según el ERS v1.0. Se publica bajo la identidad de elize, sin fines de lucro.

## Piezas

| Servicio | Qué hace |
|---|---|
| `web` (nginx) | Sirve el portal público estático con caché corta. Si el panel o la base caen, el portal sigue respondiendo con el último listado. |
| `app` (Python) | API y panel de administración en `/panel/`. Cada cambio aprobado regenera `data/publicado.json` al instante. También recibe el webhook de WhatsApp en `/webhook`. |
| `mongo` | Base no relacional (MongoDB 7): puntos, reportes, avisos, usuarios, auditoría. |
| `backup` | `mongodump` diario a `./backups`, con retención de 14 días. |

## Despliegue

Desde su computadora, un solo comando (instala Docker si falta):

```bash
./deploy.sh root@178.105.88.21 ~/.ssh/id_rsa
```

Requisito previo: el registro DNS A de `acopio.cacicustech.com` debe apuntar al servidor. Caddy obtiene y renueva el certificado HTTPS solo. O manualmente en el servidor:

```bash
cp .env.example .env        # ajustar DOMINIO y, si aplica, claves de WhatsApp
docker compose up -d --build
docker compose exec app python /app/admin/server.py crear-usuario correo@elize.ec "Nombre" administrador
```

El último comando imprime la contraseña y el secreto TOTP (segundo factor). Agréguelo a una app autenticadora. Los administradores exigen ese código al ingresar.

El portal queda en `https://DOMINIO/` y el panel en `https://DOMINIO/panel/`. Si el servidor ya tiene otro proxy en los puertos 80/443, quite el servicio `caddy` y publique `web` en otro puerto.

Restaurar un respaldo (pruébelo antes de la difusión masiva):

```bash
docker compose exec -T mongo mongorestore --archive --gzip --drop < backups/acopio-AAAA-MM-DD.gz
```

## Flujo de trabajo

1. El **operador** crea la ficha (borrador), llama al punto y **propone** pasarla a *por confirmar* o *verificado*, con medio y con quién habló.
2. Un **administrador** aprueba la propuesta o despublica en un toque. Solo entonces aparece en el portal.
3. Una verificación de más de 48 h se marca vencida en el panel y el portal la muestra como *por confirmar*.
4. Cuando un centro termina de recibir donaciones se marca **Finalizó** (el operador lo propone y un administrador lo confirma): sale del listado y del mapa, y su nombre, organización, cantón y fechas quedan en la sección «Gracias» del portal, sin teléfonos ni dirección. Los borradores que nunca se publicaron se pueden **eliminar** (la auditoría guarda una copia).
5. Toda creación, edición y cambio de estado queda en la colección `auditoria`. La API no ofrece ninguna ruta para editarla ni borrarla.

## Registro de centros y visitas

- **`/registrar/`**: formulario público para que un centro se registre. Cada envío entra como *reporte* en el panel (Reportes) con los datos ya estructurados; nunca se publica solo. Un administrador lo acepta (queda *por confirmar*), lo revisa antes o lo descarta. El nombre y teléfono de quien registra quedan en las notas internas y no se publican. Límite: 20 registros por hora por conexión, más una trampa para robots.
- **Visitas**: el portal avisa una vez por día y por dispositivo (marca guardada en el propio teléfono). El servidor guarda solo totales por día, sin IP ni identificadores. El Tablero muestra personas únicas, personas de hoy y visitas totales.

## Vista de mapa

Pestañas **Lista / Mapa**. El mapa se dibuja en SVG con los polígonos de cantón de geoecu y funciona sin señal una vez cargado. Al acercarse (vista de menos de ~0,6°, por ejemplo al tocar un grupo) se ponen debajo las calles de OpenStreetMap, con su atribución; sin señal queda el contorno. El botón **Encontrarme** pide la ubicación (no sale del teléfono), acerca el mapa a usted y lista debajo los 5 centros más cercanos. Respeta los mismos filtros que la lista. Círculo negro = verificado, cuadrado naranja = por confirmar, cruz = usted. Los puntos sin coordenadas se cuentan aparte y se ven en la lista. Admite arrastrar, pellizcar, rueda y botones de zoom.

## Identidad

Diseño discreto y sobrio a propósito, sin colores ni mensajes de marca de Elize ni de CacicusTech. Fondo blanco hueso (`#FAF8F3`), tarjetas blancas con bordes suaves, texto en tinta cálida (`#2A2620`), verde salvia (`#2F6B4D`) para las acciones y lo verificado, ámbar para lo *por confirmar* y rojo solo para el 911. Los colores viven como variables CSS al inicio de `portal/index.html`; el panel y el formulario de registro usan los mismos valores.

En el mapa cada centro es un pin de ubicación con la punta sobre sus coordenadas: verde con ✓ = verificado, ámbar con punto = por confirmar (se distinguen también sin color). La posición de la persona es un punto azul con halo. La firma va al final y discreta: «Una iniciativa de Elize y CacicusTech · Te amo Manabí», con el wordmark de elize en gris (`portal/assets/elize-gris.svg`). Los demás wordmarks quedan en `portal/assets/` por si se necesitan.

## Datos territoriales

`portal/data/territorio.json` (24 provincias, 223 cantones con centroide, 1048 parroquias) y los polígonos simplificados `geo-cantones.json` y `geo-parroquias.json` salen de [geoecu](https://github.com/f-slg/geoecu) (CONALI, CC BY). Se regeneran con:

```bash
pip install shapely
python3 tools/build_territorio.py geoecu_dpa_baja.gpkg portal/data
```

El portal identifica provincia, cantón y parroquia a partir del GPS **en el teléfono**. Los polígonos se descargan solo al tocar «Ver los más cercanos», y la ubicación no se envía ni se guarda en el servidor.

## Capturas con IA y WhatsApp

- **Capturas** (panel, todos los usuarios): se suben o pegan capturas de publicaciones de redes (Facebook, Instagram, volantes). El navegador las reduce a 1568 px y la IA (API de Claude, Anthropic) extrae cada centro de acopio que aparezca. Cada centro entra en **Reportes** marcado «Extraído con IA», con la captura al lado y la lista de datos que faltan. Nada se publica solo: un operador lo completa o confirma por teléfono y un administrador lo aprueba como siempre. Límite: 120 capturas por hora por usuario.
- **Configuración** (solo administradores): modelo y claves. El modelo elegido decide el proveedor: Claude (`claude-opus-5-5` por defecto, clave de console.anthropic.com) o DeepSeek (`deepseek-flash`, clave de platform.deepseek.com, mismo SDK por su puerta compatible con Anthropic, `https://api.deepseek.com/anthropic`). Se pueden guardar las dos claves y cambiar de modelo cuando se quiera. Con DeepSeek los datos se piden como herramienta obligatoria porque no admite salidas estructuradas; `deepseek-v4-pro` no se ofrece porque no lee imágenes. Botón «Probar conexión». Cada imagen cuesta unos centavos con Opus; Sonnet, Haiku y sobre todo DeepSeek cuestan menos.
- **WhatsApp (Meta Cloud API)**: en la misma pantalla se guardan el token de verificación, el App Secret, el token de acceso permanente (usuario del sistema), el Phone number ID y la versión de Graph. En Meta → WhatsApp → Configuración se pega el webhook `https://DOMINIO/webhook` con el mismo token de verificación y se suscribe el campo `messages`. Con la IA y el token de acceso configurados, cada foto recibida se procesa como una captura y el número responde cuántos centros recibió. Sin ellos, el mensaje queda en Reportes como texto.
- Las claves se guardan en la colección `config` de MongoDB (no en el repositorio). El panel nunca las vuelve a mostrar, solo sus últimos 4 caracteres. La auditoría registra qué campo cambió, nunca su valor. `ANTHROPIC_API_KEY`, `DEEPSEEK_API_KEY`, `WA_VERIFY_TOKEN` y `WA_APP_SECRET` del `.env` siguen funcionando como respaldo.

## Pendiente (no incluido)

- **WhatsApp**: conversación guiada por texto (preguntar los datos que faltan) y verificación del número antes de activarlo en producción.
- **Aviso de privacidad** revisado por asesoría legal (RS-05) y borrado de reportes a los 90 días (RS-03).
- Pruebas en dispositivo real y de carga (criterios de aceptación).
