-- =====================================================================
-- 00_crear_base.sql  ·  Crea la base de datos relacional (PostgreSQL 14+)
-- Ejecutar como superusuario, conectado a la base "postgres":
--   psql -h <host> -U postgres -f sql/00_crear_base.sql
-- =====================================================================
SELECT 'CREATE DATABASE tienda_bda ENCODING ''UTF8'''
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'tienda_bda')\gexec

-- Nadie, salvo los roles que se creen despues, podra conectarse.
REVOKE CONNECT ON DATABASE tienda_bda FROM PUBLIC;
