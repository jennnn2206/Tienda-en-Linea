-- =====================================================================
-- 02_roles_privilegios.sql  ·  Usuarios, roles y privilegios minimos
-- Las contrasenas NO estan en el script: se leen de variables de entorno.
--   export TIENDA_PW_APP=...  TIENDA_PW_REPORTES=...  TIENDA_PW_RESPALDO=...
--   psql -h <host> -U postgres -d tienda_bda -f sql/02_roles_privilegios.sql
-- =====================================================================
\getenv pw_app      TIENDA_PW_APP
\getenv pw_reportes TIENDA_PW_REPORTES
\getenv pw_respaldo TIENDA_PW_RESPALDO
\if :{?pw_app} \else \echo 'Falta TIENDA_PW_APP'      \quit \endif
\if :{?pw_reportes} \else \echo 'Falta TIENDA_PW_REPORTES' \quit \endif
\if :{?pw_respaldo} \else \echo 'Falta TIENDA_PW_RESPALDO' \quit \endif

SET search_path = tienda;

-- ---------- Roles de grupo (sin login) ----------------------------------
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'rol_app_tienda')  THEN CREATE ROLE rol_app_tienda  NOLOGIN; END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'rol_reportes')    THEN CREATE ROLE rol_reportes    NOLOGIN; END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'rol_respaldo')    THEN CREATE ROLE rol_respaldo    NOLOGIN; END IF;
END $$;

-- ---------- Usuarios con login (contrasena cifrada con SCRAM) -----------
SET password_encryption = 'scram-sha-256';
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'usr_app')      THEN CREATE ROLE usr_app      LOGIN CONNECTION LIMIT 20; END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'usr_reportes') THEN CREATE ROLE usr_reportes LOGIN CONNECTION LIMIT 5;  END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'usr_respaldo') THEN CREATE ROLE usr_respaldo LOGIN CONNECTION LIMIT 2;  END IF;
END $$;
ALTER ROLE usr_app      PASSWORD :'pw_app';
ALTER ROLE usr_reportes PASSWORD :'pw_reportes';
ALTER ROLE usr_respaldo PASSWORD :'pw_respaldo';

GRANT rol_app_tienda TO usr_app;
GRANT rol_reportes   TO usr_reportes;
GRANT rol_respaldo   TO usr_respaldo;
GRANT pg_read_all_data TO rol_respaldo;            -- lectura completa para pg_dump

-- ---------- Conexion y esquema ------------------------------------------
GRANT CONNECT ON DATABASE tienda_bda TO rol_app_tienda, rol_reportes, rol_respaldo;
GRANT USAGE   ON SCHEMA tienda       TO rol_app_tienda, rol_reportes, rol_respaldo;
REVOKE ALL ON ALL TABLES    IN SCHEMA tienda FROM rol_app_tienda, rol_reportes;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA tienda FROM rol_app_tienda, rol_reportes;

-- ---------- Aplicacion: lo estrictamente necesario ----------------------
GRANT SELECT ON ALL TABLES IN SCHEMA tienda TO rol_app_tienda;
GRANT INSERT ON clientes, categorias, productos, pedidos, detalle_pedido, auditoria_inventario
      TO rol_app_tienda;
-- UPDATE por columnas: la aplicacion no puede alterar ids, sku ni fechas de creacion.
GRANT UPDATE (nombre, id_categoria, precio, stock, activo, version, actualizado_en)
      ON productos TO rol_app_tienda;
GRANT UPDATE (nombre, telefono)           ON clientes TO rol_app_tienda;
GRANT UPDATE (estado, cancelado_en)       ON pedidos  TO rol_app_tienda;
GRANT UPDATE (stock)                      ON demo_concurrencia TO rol_app_tienda;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA tienda TO rol_app_tienda;
-- Sin DELETE en ninguna tabla: los pedidos y la bitacora no se borran, se cancelan.

-- ---------- Reportes: solo lectura de vistas ----------------------------
GRANT SELECT ON v_ventas_por_producto, v_ventas_por_categoria TO rol_reportes;

-- ---------- Valores por defecto para objetos futuros --------------------
ALTER DEFAULT PRIVILEGES IN SCHEMA tienda GRANT SELECT ON TABLES TO rol_respaldo;
