#!/bin/sh
# Uso (desde su computadora): ./deploy.sh root@178.105.88.21 [~/.ssh/id_rsa]
# Instala Docker si falta, trae la última versión y levanta todo. Idempotente.
set -e
H="${1:?uso: ./deploy.sh usuario@servidor [llave]}"; K="${2:+-i $2}"
ssh $K "$H" 'sh -s' <<'REMOTO'
set -e
command -v docker >/dev/null || curl -fsSL https://get.docker.com | sh
[ -d /opt/unidos ] || git clone https://github.com/evelez6082/unidos.git /opt/unidos
cd /opt/unidos && git pull --ff-only
[ -f .env ] || cp .env.example .env
docker compose up -d --build
echo "Listo. Cree el primer administrador con:"
echo "  cd /opt/unidos && docker compose exec app python /app/admin/server.py crear-usuario CORREO \"Nombre\" administrador"
REMOTO
