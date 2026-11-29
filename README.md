# Tienda en línea · PostgreSQL + MongoDB + FastAPI

**Materia:** Bases de Datos Avanzadas · **Profesor:** Fernando de Jesús Martínez Chacón
**Equipo:** Jennifer Briceño y Diego Abel Jonapa Urbina

Sistema de tienda en línea que usa **dos bases de datos**, cada una para lo que mejor hace:

| Base | Guarda | Por qué ahí |
|---|---|---|
| **PostgreSQL** (relacional) | clientes, productos (precio y stock), pedidos, detalle, bitácora de inventario | Necesita transacciones ACID, restricciones e integridad entre tablas. Es la **fuente de verdad** del dinero y el inventario. |
| **MongoDB** (no relacional) | ficha del producto (descripción, etiquetas, atributos que cambian por categoría), reseñas, carritos | Documentos flexibles, escrituras atómicas por documento y datos temporales (los carritos expiran solos). |

Se enlazan por `sku` y `id_cliente`. La interfaz es web (FastAPI + HTML/CSS/JS) y opera sobre ambas bases.

## Qué cubre cada requisito del proyecto

| Requisito | Dónde está |
|---|---|
| Transacciones | `RepositorioPostgres._crear_pedido_tx` / `_cancelar_tx` (todo o nada); MongoDB: reseña + resumen (transacción opcional o compensación) |
| Concurrencia | `SELECT … FOR UPDATE` en orden fijo, bloqueo optimista con `version`, `CHECK (stock >= 0)`, índice único en reseñas; pestaña **Concurrencia** de la interfaz |
| Conexión remota | Todo se configura por URL en `.env` (`sslmode=require`, `mongodb+srv://`); la pestaña de salud indica si cada base es *remota* o *local* |
| Seguridad | Roles de mínimo privilegio (`sql/02_…`, `mongo/02_…`), SCRAM-SHA-256, TLS, contraseñas fuera del código, consultas parametrizadas, escape de texto en el navegador |
| Respaldo | `respaldo/respaldo.sh` (pg_dump + mongodump + copia remota + SHA-256) y `respaldo/restaurar.sh` |
| Consultas eficientes | Índices en `sql/01_…` y `mongo/01_…`; evidencia con `EXPLAIN ANALYZE` en el PDF |

## Estructura

```text
sql/        00_crear_base · 01_crear_tablas · 02_roles_privilegios · 03_datos_ejemplo
mongo/      01_crear_colecciones.js · 02_usuarios_roles.js · 03_datos_ejemplo.js · catalogo_ejemplo.json
app/        config · errores · repo_postgres · repo_mongo · servicio · conexiones · web/api.py
web/static/ index.html · css/ · js/app.js          (frontend sin frameworks)
respaldo/   respaldo.sh · restaurar.sh
scripts/    seed_mongo.py                           (carga el catálogo sin necesitar mongosh)
pruebas/    test_postgres · test_mongo · test_api
docs/       PDF de documentación, guion del video, evidencia
```

## Puesta en marcha

### 1. Crear las bases (una sola vez)

**PostgreSQL** (servidor propio o un servicio en la nube que permita roles, p. ej. Neon, Supabase o una VM):

```bash
export TIENDA_PW_APP=...  TIENDA_PW_REPORTES=...  TIENDA_PW_RESPALDO=...   # contraseñas fuertes
psql -h HOST -U postgres -f sql/00_crear_base.sql
psql -h HOST -U postgres -d tienda_bda -f sql/01_crear_tablas.sql
psql -h HOST -U postgres -d tienda_bda -f sql/02_roles_privilegios.sql
psql -h HOST -U postgres -d tienda_bda -f sql/03_datos_ejemplo.sql
```

**MongoDB** (Atlas gratuito o servidor propio):

```bash
mongosh "<URI_ADMIN>" mongo/01_crear_colecciones.js
export MONGO_PW_APP=... MONGO_PW_REPORTES=... MONGO_PW_RESPALDO=...       # solo en servidor propio
mongosh "<URI_ADMIN>" mongo/02_usuarios_roles.js
mongosh "<URI_ADMIN>" mongo/03_datos_ejemplo.js
```

> En **MongoDB Atlas** los usuarios se crean en *Database Access* (con el rol `readWrite` sobre `tienda_bda` para la aplicación); el script 02 aplica a servidores autogestionados.
> Si no tienes `mongosh`, `python3 -m scripts.seed_mongo` crea índices y carga el catálogo (usa la URI de `.env`).

### 2. Configurar y ejecutar

```bash
python3 -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                   # llena PG_DSN y MONGO_URI (NUNCA subas .env)
uvicorn app.web.api:app --reload
```

Abre **http://127.0.0.1:8000**. La documentación interactiva de la API está en `/docs`.
Si una base no responde, el servidor arranca igual: la API contesta 503 con el motivo y se reconecta sola.

## Interfaz

| Pestaña | Qué hace |
|---|---|
| Catálogo | Productos (precio y stock de PostgreSQL + ficha, etiquetas y atributos de MongoDB), filtro por categoría y etiqueta, reseñas |
| Carrito | Carrito en MongoDB; **Confirmar compra** ejecuta la transacción en PostgreSQL |
| Pedidos | Historial, detalle y cancelación (devuelve el stock) |
| Administración | Alta y edición de productos (en ambas bases) y de clientes |
| Reportes | Ventas por categoría y productos más vendidos (con el usuario de solo lectura) y bitácora de inventario |
| Concurrencia | Compradores simultáneos sobre una pieza: sin bloqueo (sobreventa) contra con bloqueo (correcto) |

## API (resumen)

| Método y ruta | Descripción |
|---|---|
| `GET /api/salud` | Estado de ambas bases y si son remotas |
| `GET/POST /api/productos` · `GET/PATCH /api/productos/{sku}` | Catálogo (PATCH exige `version`: bloqueo optimista) |
| `GET/POST /api/productos/{sku}/resenas` | Reseñas (solo si el cliente compró el producto) |
| `GET/POST /api/clientes` | Clientes |
| `GET/POST/DELETE /api/clientes/{id}/carrito` · `POST …/comprar` | Carrito y compra |
| `GET /api/pedidos` · `GET /api/pedidos/{id}` · `POST /api/pedidos/{id}/cancelar` | Pedidos |
| `GET /api/reportes` · `GET /api/auditoria` | Reportes y bitácora |
| `POST /api/demo/concurrencia` | Demostración de concurrencia |

Errores: JSON `{"error": "...", "mensaje": "texto en español"}`. Códigos: 422 validación, 404 no encontrado, 409 duplicado / stock insuficiente / conflicto de versión, 503 sin conexión, 500 error de base de datos.

## Pruebas

```bash
# Necesitan PostgreSQL de PRUEBAS con los scripts sql/ ya ejecutados (crean productos con SKU únicos).
export TEST_PG_DSN="postgresql://usr_app:CLAVE@127.0.0.1:5432/tienda_bda"
export TEST_PG_DSN_REPORTES="postgresql://usr_reportes:CLAVE@127.0.0.1:5432/tienda_bda"
python3 -m unittest discover -s pruebas -t . -v
```

Cubren: compras simultáneas sin sobreventa, atomicidad, interbloqueos con pedidos cruzados, cancelaciones simultáneas, bloqueo optimista, `CHECK` de stock, privilegios por usuario (contraseña incorrecta, `DELETE` y `DROP` denegados, reportes de solo lectura), la capa MongoDB y todos los códigos de error de la API.
**Nota:** MongoDB se prueba con `mongomock` (simulación en memoria): no verifica `$jsonSchema`, TTL ni transacciones; eso se comprueba contra el servidor real.

## Respaldo

```bash
export PG_DSN_RESPALDO="postgresql://usr_respaldo:CLAVE@HOST:5432/tienda_bda?sslmode=require"
export MONGO_URI_RESPALDO="mongodb+srv://usr_respaldo:CLAVE@CLUSTER/..."
export DESTINO_REMOTO="usuario@servidor:/respaldos/tienda"      # copia remota por SSH (opcional)
./respaldo/respaldo.sh                                          # programar con cron (ver encabezado)
./respaldo/restaurar.sh respaldo/copias/<fecha>                 # restaura en una base NUEVA para comprobarlo
```

Requiere `pg_dump`/`pg_restore` (cliente de PostgreSQL), `mongodump`/`mongorestore` ([MongoDB Database Tools](https://www.mongodb.com/try/download/database-tools)) y `rsync` + SSH con llave para la copia remota.

## Seguridad: reglas que no deben romperse

- `.env` y las carpetas de respaldo están en `.gitignore`: **no los subas**. Rota cualquier contraseña que se haya compartido.
- La aplicación se conecta con `usr_app` (sin `DELETE` ni `DROP`), nunca como `postgres`.
- Los reportes usan `usr_reportes` (solo vistas) y el respaldo `usr_respaldo` (solo lectura).
