#!/usr/bin/env bash
# =====================================================================
# respaldo.sh · Respaldo de PostgreSQL (pg_dump) y MongoDB (mongodump)
#  1. Genera las copias con un usuario de SOLO LECTURA (usr_respaldo).
#  2. Verifica que se puedan leer y calcula sumas SHA-256 (integridad).
#  3. Las copia a un servidor REMOTO por SSH/rsync (si DESTINO_REMOTO esta definido).
#  4. Borra copias locales con mas de RETENCION_DIAS dias.
# Variables (desde el entorno o respaldo/.env.respaldo, que NO se sube a Git):
#   PG_DSN_RESPALDO     postgresql://usr_respaldo:CLAVE@host:5432/tienda_bda?sslmode=require
#   MONGO_URI_RESPALDO  mongodb+srv://usr_respaldo:CLAVE@cluster/...      (o OMITIR_MONGO=1)
#   DESTINO_REMOTO      usuario@servidor:/ruta/respaldos                  (opcional)
#   DIR_RESPALDO        carpeta local (por defecto ./respaldo/copias)
#   RETENCION_DIAS      dias que se conservan las copias locales (14)
# Programarlo con cron (todos los dias a las 02:00):
#   0 2 * * * /ruta/proyecto/respaldo/respaldo.sh >> /var/log/respaldo_tienda.log 2>&1
# =====================================================================
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f respaldo/.env.respaldo ] && set -a && . respaldo/.env.respaldo && set +a

DIR="${DIR_RESPALDO:-./respaldo/copias}"
RETENCION="${RETENCION_DIAS:-14}"
FECHA="$(date +%Y%m%d_%H%M%S)"
DESTINO="$DIR/$FECHA"
log() { echo "[$(date '+%F %T')] $*"; }
falta() { echo "ERROR: $*" >&2; exit 1; }

command -v pg_dump >/dev/null    || falta "pg_dump no esta instalado (paquete postgresql-client)."
[ -n "${PG_DSN_RESPALDO:-}" ]    || falta "Define PG_DSN_RESPALDO."
mkdir -p "$DESTINO"; umask 077     # las copias solo las lee su duena

log "PostgreSQL: pg_dump formato custom (comprimido)…"
pg_dump --format=custom --no-owner --no-privileges --dbname="$PG_DSN_RESPALDO" \
        --file="$DESTINO/postgres.dump"
pg_restore --list "$DESTINO/postgres.dump" >/dev/null     # verifica que la copia sea legible
log "PostgreSQL OK ($(du -h "$DESTINO/postgres.dump" | cut -f1))"

if [ "${OMITIR_MONGO:-0}" = "1" ]; then
  log "MongoDB omitido (OMITIR_MONGO=1)"
else
  command -v mongodump >/dev/null || falta "mongodump no esta instalado (MongoDB Database Tools)."
  [ -n "${MONGO_URI_RESPALDO:-}" ] || falta "Define MONGO_URI_RESPALDO."
  log "MongoDB: mongodump…"
  mongodump --uri="$MONGO_URI_RESPALDO" --db="${MONGO_DB:-tienda_bda}" --gzip \
            --archive="$DESTINO/mongo.archive.gz"
  log "MongoDB OK ($(du -h "$DESTINO/mongo.archive.gz" | cut -f1))"
fi

( cd "$DESTINO" && sha256sum * > SHA256SUMS )
log "Sumas de verificacion guardadas en $DESTINO/SHA256SUMS"

if [ -n "${DESTINO_REMOTO:-}" ]; then
  command -v rsync >/dev/null || falta "rsync no esta instalado."
  log "Copiando al servidor remoto $DESTINO_REMOTO …"
  rsync -az --partial -e "ssh -o BatchMode=yes -o StrictHostKeyChecking=yes" "$DESTINO" "$DESTINO_REMOTO/"
  # Comprueba en el remoto que los archivos llegaron intactos.
  host="${DESTINO_REMOTO%%:*}"; ruta="${DESTINO_REMOTO#*:}"
  ssh -o BatchMode=yes "$host" "cd '$ruta/$FECHA' && sha256sum -c SHA256SUMS" >/dev/null \
      && log "Copia remota verificada" || falta "La copia remota no coincide con las sumas SHA-256."
else
  log "DESTINO_REMOTO no definido: la copia queda solo en esta maquina."
fi

find "$DIR" -mindepth 1 -maxdepth 1 -type d -mtime +"$RETENCION" -exec rm -rf {} + 2>/dev/null || true
log "Respaldo completo: $DESTINO"
