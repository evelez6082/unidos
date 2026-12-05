#!/bin/sh
# Copia el portal al volumen compartido con nginx. No pisa el último listado publicado.
set -e
for f in $(cd /app/portal-src && find . -type f ! -name publicado.json ! -name index.html); do
  mkdir -p "/portal/$(dirname "$f")"; cp "/app/portal-src/$f" "/portal/$f"
done
[ -f /portal/index.html ] || cp /app/portal-src/index.html /portal/index.html
[ -f /portal/data/publicado.json ] || cp /app/portal-src/data/publicado.json /portal/data/publicado.json
# index.html cambia con la plantilla: se actualiza conservando el listado sin JS
python - <<'PY'
import re
n=open("/app/portal-src/index.html",encoding="utf-8").read(); o=open("/portal/index.html",encoding="utf-8").read()
m=re.search(r"<!--NS-->.*?<!--/NS-->",o,re.S)
if m: n=re.sub(r"<!--NS-->.*?<!--/NS-->",lambda _:m.group(0),n,flags=re.S)
open("/portal/index.html","w",encoding="utf-8").write(n)
PY
exec "$@"
