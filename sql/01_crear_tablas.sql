-- =====================================================================
-- 01_crear_tablas.sql  ·  Esquema, tablas, restricciones e indices
--   psql -h <host> -U postgres -d tienda_bda -f sql/01_crear_tablas.sql
-- Es idempotente: puede ejecutarse varias veces.
-- =====================================================================
CREATE SCHEMA IF NOT EXISTS tienda;
REVOKE ALL ON SCHEMA public FROM PUBLIC;          -- el esquema public queda cerrado
SET search_path = tienda;

-- ---------- Catalogos y entidades -------------------------------------
CREATE TABLE IF NOT EXISTS categorias (
    id_categoria  SMALLSERIAL PRIMARY KEY,
    nombre        VARCHAR(60) NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS clientes (
    id_cliente  BIGSERIAL    PRIMARY KEY,
    nombre      VARCHAR(100) NOT NULL CHECK (length(trim(nombre)) > 0),
    correo      VARCHAR(150) NOT NULL UNIQUE CHECK (correo LIKE '%_@_%.__%'),
    telefono    VARCHAR(20),
    creado_en   TIMESTAMPTZ  NOT NULL DEFAULT now()
);

-- "version" implementa bloqueo OPTIMISTA para ediciones concurrentes del
-- catalogo; "stock" se protege con bloqueo PESIMISTA (SELECT ... FOR UPDATE)
-- y con la restriccion CHECK (stock >= 0) como ultima barrera.
CREATE TABLE IF NOT EXISTS productos (
    id_producto    BIGSERIAL     PRIMARY KEY,
    sku            VARCHAR(30)   NOT NULL UNIQUE CHECK (sku ~ '^[A-Z0-9-]+$'),
    nombre         VARCHAR(120)  NOT NULL,
    id_categoria   SMALLINT      NOT NULL REFERENCES categorias(id_categoria),
    precio         NUMERIC(10,2) NOT NULL CHECK (precio > 0),
    stock          INTEGER       NOT NULL CHECK (stock >= 0),
    activo         BOOLEAN       NOT NULL DEFAULT TRUE,
    version        INTEGER       NOT NULL DEFAULT 1,
    creado_en      TIMESTAMPTZ   NOT NULL DEFAULT now(),
    actualizado_en TIMESTAMPTZ   NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS pedidos (
    id_pedido   BIGSERIAL     PRIMARY KEY,
    id_cliente  BIGINT        NOT NULL REFERENCES clientes(id_cliente),
    estado      VARCHAR(12)   NOT NULL DEFAULT 'CONFIRMADO'
                CHECK (estado IN ('CONFIRMADO','CANCELADO')),
    total       NUMERIC(12,2) NOT NULL CHECK (total >= 0),
    creado_en   TIMESTAMPTZ   NOT NULL DEFAULT now(),
    cancelado_en TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS detalle_pedido (
    id_pedido        BIGINT        NOT NULL REFERENCES pedidos(id_pedido),
    id_producto      BIGINT        NOT NULL REFERENCES productos(id_producto),
    cantidad         INTEGER       NOT NULL CHECK (cantidad > 0),
    precio_unitario  NUMERIC(10,2) NOT NULL CHECK (precio_unitario > 0),
    PRIMARY KEY (id_pedido, id_producto)
);

-- Bitacora de inventario: toda variacion de stock deja rastro.
CREATE TABLE IF NOT EXISTS auditoria_inventario (
    id_auditoria  BIGSERIAL   PRIMARY KEY,
    id_producto   BIGINT      NOT NULL REFERENCES productos(id_producto),
    cambio        INTEGER     NOT NULL,
    motivo        VARCHAR(40) NOT NULL,
    id_pedido     BIGINT      REFERENCES pedidos(id_pedido),
    usuario_bd    NAME        NOT NULL DEFAULT current_user,
    fecha         TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Tabla auxiliar solo para la demostracion de concurrencia (no toca datos reales).
CREATE TABLE IF NOT EXISTS demo_concurrencia (
    id     SMALLINT PRIMARY KEY,
    nombre VARCHAR(60) NOT NULL,
    stock  INTEGER     NOT NULL CHECK (stock >= 0)
);
INSERT INTO demo_concurrencia VALUES (1, 'Pieza unica de demostracion', 1)
ON CONFLICT (id) DO NOTHING;

-- ---------- Disparador: marca de tiempo de actualizacion ---------------
CREATE OR REPLACE FUNCTION tienda.fn_actualizado_en() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    NEW.actualizado_en := now();
    RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS trg_productos_actualizado ON productos;
CREATE TRIGGER trg_productos_actualizado
    BEFORE UPDATE ON productos
    FOR EACH ROW EXECUTE FUNCTION tienda.fn_actualizado_en();

-- ---------- Indices (consultas eficientes) ------------------------------
-- Pedidos de un cliente, del mas reciente al mas antiguo.
CREATE INDEX IF NOT EXISTS idx_pedidos_cliente_fecha ON pedidos (id_cliente, creado_en DESC);
-- Recorrer las ventas de un producto (reportes y verificacion de compra).
CREATE INDEX IF NOT EXISTS idx_detalle_producto      ON detalle_pedido (id_producto);
-- Filtrar el catalogo por categoria solo entre productos activos.
CREATE INDEX IF NOT EXISTS idx_productos_cat_activos ON productos (id_categoria) WHERE activo;
-- Bitacora por producto.
CREATE INDEX IF NOT EXISTS idx_auditoria_producto    ON auditoria_inventario (id_producto, fecha DESC);

-- ---------- Vistas para reportes ----------------------------------------
CREATE OR REPLACE VIEW v_ventas_por_producto AS
SELECT p.id_producto, p.sku, p.nombre, c.nombre AS categoria,
       SUM(d.cantidad)                         AS unidades,
       SUM(d.cantidad * d.precio_unitario)     AS ingresos
FROM detalle_pedido d
JOIN pedidos   o ON o.id_pedido    = d.id_pedido AND o.estado = 'CONFIRMADO'
JOIN productos p ON p.id_producto  = d.id_producto
JOIN categorias c ON c.id_categoria = p.id_categoria
GROUP BY p.id_producto, p.sku, p.nombre, c.nombre;

CREATE OR REPLACE VIEW v_ventas_por_categoria AS
SELECT categoria, SUM(unidades) AS unidades, SUM(ingresos) AS ingresos
FROM v_ventas_por_producto
GROUP BY categoria;
