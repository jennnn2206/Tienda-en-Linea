#!/usr/bin/env bash
# =====================================================================
# restaurar.sh · Restaura un respaldo en una base NUEVA para comprobarlo.
#   respaldo/restaurar.sh respaldo/copias/20261128_020000 [nombre_base_destino]
# Variables: PG_ADMIN_DSN (usuario con permiso CREATEDB, hacia la base "postgres")
#            MONGO_URI_ADMIN (para restaurar MongoDB; opcional si OMITIR_MONGO=1)
# NUNCA restaura sobre la base original: crea "tienda_bda_restaurada" por defecto.
# =====================================================================
set -euo pipefail
COPIA="${1:?Indica la carpeta del respaldo}"
BASE="${2:-tienda_bda_restaurada}"
[ -f "$COPIA/postgres.dump" ] || { echo "No hay postgres.dump en $COPIA" >&2; exit 1; }
( cd "$COPIA" && sha256sum -c SHA256SUMS )                   # integridad antes de restaurar

echo "Creando base $BASE y restaurando…"
psql "${PG_ADMIN_DSN:?Define PG_ADMIN_DSN}" -v ON_ERROR_STOP=1 -c "DROP DATABASE IF EXISTS \"$BASE\"" \
     -c "CREATE DATABASE \"$BASE\""
DSN_DESTINO="$(python3 - "$PG_ADMIN_DSN" "$BASE" <<'PY'
import sys
from urllib.parse import urlsplit, urlunsplit
u = urlsplit(sys.argv[1]); print(urlunsplit(u._replace(path="/" + sys.argv[2])))
PY
)"
pg_restore --no-owner --exit-on-error --dbname="$DSN_DESTINO" "$COPIA/postgres.dump"
psql "$DSN_DESTINO" -At -c "SELECT 'productos=' || count(*) FROM tienda.productos" \
                         -c "SELECT 'pedidos='   || count(*) FROM tienda.pedidos"

if [ "${OMITIR_MONGO:-0}" != "1" ] && [ -f "$COPIA/mongo.archive.gz" ]; then
  echo "Restaurando MongoDB en la base ${BASE}…"
  mongorestore --uri="${MONGO_URI_ADMIN:?Define MONGO_URI_ADMIN}" --gzip \
               --archive="$COPIA/mongo.archive.gz" --nsFrom='tienda_bda.*' --nsTo="${BASE}.*" --drop
fi
echo "Restauracion terminada en la base $BASE"
