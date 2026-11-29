"""Utilidades compartidas por las pruebas."""
import os
import uuid
import unittest

import psycopg

from app.repo_postgres import RepositorioPostgres, crear_pool
from app.errores import ErrorDeConexion

DSN_APP = os.getenv("TEST_PG_DSN", "postgresql://usr_app:app_test_pw@127.0.0.1:5433/tienda_bda")
DSN_REPORTES = os.getenv("TEST_PG_DSN_REPORTES",
                         "postgresql://usr_reportes:rep_test_pw@127.0.0.1:5433/tienda_bda")

_pool = None


def repo_pg():
    """Repositorio sobre la base de PRUEBAS. Si no hay PostgreSQL, se omite la prueba."""
    global _pool
    if _pool is None:
        try:
            _pool = crear_pool(DSN_APP, 12)
        except ErrorDeConexion as e:
            raise unittest.SkipTest("PostgreSQL de pruebas no disponible: " + e.mensaje)
    return RepositorioPostgres(_pool)


def sku_nuevo(prefijo="T"):
    return f"{prefijo}-{uuid.uuid4().hex[:10].upper()}"


def producto_prueba(repo, stock, precio=100, categoria="Pruebas"):
    sku = sku_nuevo()
    repo.crear_producto(sku, f"Producto {sku}", categoria, precio, stock)
    return sku


def cliente_prueba(repo):
    return repo.crear_cliente("Cliente Prueba", f"{uuid.uuid4().hex[:8]}@prueba.com")["id_cliente"]
