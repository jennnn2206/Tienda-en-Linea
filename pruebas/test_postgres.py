"""Pruebas contra PostgreSQL REAL: transacciones, concurrencia y privilegios.
Usan SKU unicos; ejecutar solo en una base de pruebas/desarrollo."""
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor

import psycopg

from app.errores import (ErrorDeValidacion, ErrorDeVersion, ErrorDuplicado,
                         ErrorStockInsuficiente)
from pruebas.comunes import (DSN_APP, DSN_REPORTES, cliente_prueba, producto_prueba,
                             repo_pg)


class TestConcurrencia(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.repo = repo_pg()
        cls.cliente = cliente_prueba(cls.repo)

    def test_compras_simultaneas_no_sobrevenden(self):
        sku = producto_prueba(self.repo, stock=5)

        def comprar(_):
            try:
                self.repo.crear_pedido(self.cliente, {sku: 1})
                return True
            except ErrorStockInsuficiente:
                return False

        with ThreadPoolExecutor(20) as ex:
            resultados = list(ex.map(comprar, range(20)))
        self.assertEqual(sum(resultados), 5)                     # exactamente el stock
        self.assertEqual(self.repo.obtener_producto(sku)["stock"], 0)
        vendidas = sum(a["cambio"] for a in self.repo.auditoria(sku) if a["motivo"] == "VENTA")
        self.assertEqual(vendidas, -5)                           # la bitacora cuadra

    def test_pedido_es_atomico(self):
        a = producto_prueba(self.repo, stock=10)
        b = producto_prueba(self.repo, stock=1)
        antes = len(self.repo.listar_pedidos(self.cliente))
        with self.assertRaises(ErrorStockInsuficiente):
            self.repo.crear_pedido(self.cliente, {a: 3, b: 2})   # b no alcanza
        self.assertEqual(self.repo.obtener_producto(a)["stock"], 10)   # a NO se desconto
        self.assertEqual(self.repo.obtener_producto(b)["stock"], 1)
        self.assertEqual(len(self.repo.listar_pedidos(self.cliente)), antes)

    def test_pedidos_cruzados_no_causan_interbloqueo(self):
        a = producto_prueba(self.repo, stock=500)
        b = producto_prueba(self.repo, stock=500)
        errores = []

        def hilo(orden):
            try:
                for _ in range(25):
                    self.repo.crear_pedido(self.cliente, {orden[0]: 1, orden[1]: 1})
            except Exception as e:      # noqa: BLE001
                errores.append(e)

        h = [threading.Thread(target=hilo, args=((a, b),)),
             threading.Thread(target=hilo, args=((b, a),)),
             threading.Thread(target=hilo, args=((a, b),)),
             threading.Thread(target=hilo, args=((b, a),))]
        [x.start() for x in h]; [x.join() for x in h]
        self.assertEqual(errores, [])
        self.assertEqual(self.repo.obtener_producto(a)["stock"], 400)
        self.assertEqual(self.repo.obtener_producto(b)["stock"], 400)

    def test_cancelar_devuelve_stock_una_sola_vez(self):
        sku = producto_prueba(self.repo, stock=4)
        pedido = self.repo.crear_pedido(self.cliente, {sku: 3})
        self.assertEqual(self.repo.obtener_producto(sku)["stock"], 1)
        self.repo.cancelar_pedido(pedido["id_pedido"])
        self.assertEqual(self.repo.obtener_producto(sku)["stock"], 4)
        with self.assertRaises(ErrorDuplicado):
            self.repo.cancelar_pedido(pedido["id_pedido"])
        self.assertEqual(self.repo.obtener_producto(sku)["stock"], 4)

    def test_cancelaciones_simultaneas_devuelven_stock_una_vez(self):
        sku = producto_prueba(self.repo, stock=4)
        pedido = self.repo.crear_pedido(self.cliente, {sku: 4})

        def cancelar(_):
            try:
                self.repo.cancelar_pedido(pedido["id_pedido"]); return True
            except ErrorDuplicado:
                return False
        with ThreadPoolExecutor(6) as ex:
            res = list(ex.map(cancelar, range(6)))
        self.assertEqual(sum(res), 1)
        self.assertEqual(self.repo.obtener_producto(sku)["stock"], 4)

    def test_bloqueo_optimista_detecta_edicion_vieja(self):
        sku = producto_prueba(self.repo, stock=2)
        v = self.repo.obtener_producto(sku)["version"]
        self.repo.actualizar_producto(sku, v, {"precio": 150})          # primera persona
        with self.assertRaises(ErrorDeVersion):                         # segunda, con version vieja
            self.repo.actualizar_producto(sku, v, {"precio": 175})
        self.assertEqual(float(self.repo.obtener_producto(sku)["precio"]), 150.0)

    def test_check_impide_stock_negativo(self):
        sku = producto_prueba(self.repo, stock=1)
        v = self.repo.obtener_producto(sku)["version"]
        with self.assertRaises(ErrorDeValidacion):
            self.repo.actualizar_producto(sku, v, {"stock": -1})

    def test_demo_muestra_el_problema_y_la_solucion(self):
        inseguro = self.repo.demo_concurrencia("inseguro", 4)
        self.assertTrue(inseguro["sobreventa"])                  # vende 4 con stock 1
        seguro = self.repo.demo_concurrencia("seguro", 4)
        self.assertEqual(seguro["vendidos"], 1)
        self.assertFalse(seguro["sobreventa"])


class TestPrivilegios(unittest.TestCase):
    """Verifica el modelo de seguridad con conexiones reales de cada usuario."""

    def setUp(self):
        repo_pg()          # omite si no hay base

    def intentar(self, dsn, sql):
        with psycopg.connect(dsn) as c:
            c.execute(sql)

    def test_app_no_puede_borrar_ni_alterar_estructura(self):
        for sql in ("DELETE FROM tienda.pedidos", "DROP TABLE tienda.pedidos",
                    "UPDATE tienda.productos SET sku='X' WHERE false",
                    "TRUNCATE tienda.clientes"):
            with self.subTest(sql=sql), self.assertRaises(psycopg.errors.InsufficientPrivilege):
                self.intentar(DSN_APP, sql)

    def test_reportes_solo_lee_vistas(self):
        with psycopg.connect(DSN_REPORTES) as c:
            c.execute("SELECT * FROM tienda.v_ventas_por_categoria").fetchall()
        for sql in ("SELECT * FROM tienda.clientes", "INSERT INTO tienda.categorias(nombre) VALUES ('x')"):
            with self.subTest(sql=sql), self.assertRaises(psycopg.errors.InsufficientPrivilege):
                self.intentar(DSN_REPORTES, sql)

    def test_contrasena_incorrecta_se_rechaza(self):
        malo = DSN_APP.replace(DSN_APP.split(":")[2].split("@")[0], "incorrecta")
        with self.assertRaises(psycopg.OperationalError):
            psycopg.connect(malo, connect_timeout=4)


if __name__ == "__main__":
    unittest.main()
