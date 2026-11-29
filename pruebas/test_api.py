"""Pruebas de la API completa: PostgreSQL real + MongoDB simulado (mongomock)."""
import unittest

import mongomock
from fastapi.testclient import TestClient

from app.errores import ErrorDeConfiguracion
from app.repo_mongo import RepositorioMongo
from app.servicio import Tienda
from app.web import api
from pruebas.comunes import cliente_prueba, producto_prueba, repo_pg, sku_nuevo
from pruebas.test_mongo import repo_nuevo


class TestApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pg = repo_pg()
        cls.mongo = repo_nuevo()
        api.estado.tienda = Tienda(cls.pg, cls.mongo)
        cls.http = TestClient(api.app)

    @classmethod
    def tearDownClass(cls):
        api.estado.tienda = None

    def nuevo_producto(self, stock=5):
        sku = sku_nuevo("API")
        r = self.http.post("/api/productos", json={
            "sku": sku, "nombre": "Producto de prueba", "categoria": "Pruebas", "precio": 99.5,
            "stock": stock, "descripcion": "d", "etiquetas": ["prueba"], "atributos": {"color": "rojo"}})
        self.assertEqual(r.status_code, 201, r.text)
        return sku

    def nuevo_cliente(self):
        return cliente_prueba(self.pg)

    # ---------------------------------------------------------------
    def test_flujo_completo_compra_y_resena(self):
        sku, cli = self.nuevo_producto(3), self.nuevo_cliente()
        r = self.http.post(f"/api/clientes/{cli}/carrito", json={"sku": sku, "cantidad": 2})
        self.assertEqual(r.status_code, 200)
        self.assertAlmostEqual(r.json()["total"], 199.0)
        compra = self.http.post(f"/api/clientes/{cli}/comprar")
        self.assertEqual(compra.status_code, 201, compra.text)
        self.assertEqual(self.http.get(f"/api/productos/{sku}").json()["stock"], 1)
        self.assertEqual(self.http.get(f"/api/clientes/{cli}/carrito").json()["items"], [])  # se vacio
        res = self.http.post(f"/api/productos/{sku}/resenas",
                             json={"id_cliente": cli, "calificacion": 5, "comentario": "Excelente"})
        self.assertEqual(res.status_code, 201, res.text)
        self.assertEqual(self.http.get(f"/api/productos/{sku}").json()["promedio"], 5.0)

    def test_catalogo_une_las_dos_bases(self):
        sku = self.nuevo_producto()
        prod = self.http.get(f"/api/productos/{sku}").json()
        self.assertEqual(prod["atributos"], {"color": "rojo"})      # viene de MongoDB
        self.assertEqual(prod["stock"], 5)                          # viene de PostgreSQL
        por_etiqueta = self.http.get("/api/productos", params={"etiqueta": "prueba"}).json()
        self.assertIn(sku, [p["sku"] for p in por_etiqueta])

    def test_stock_insuficiente_es_409(self):
        sku, cli = self.nuevo_producto(1), self.nuevo_cliente()
        self.http.post(f"/api/clientes/{cli}/carrito", json={"sku": sku, "cantidad": 2})
        r = self.http.post(f"/api/clientes/{cli}/comprar")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["error"], "stock_insuficiente")
        self.assertEqual(self.http.get(f"/api/productos/{sku}").json()["stock"], 1)

    def test_resena_exige_compra_previa(self):
        sku, cli = self.nuevo_producto(), self.nuevo_cliente()
        r = self.http.post(f"/api/productos/{sku}/resenas", json={"id_cliente": cli, "calificacion": 4})
        self.assertEqual(r.status_code, 422)

    def test_resena_duplicada_es_409(self):
        sku, cli = self.nuevo_producto(), self.nuevo_cliente()
        self.http.post(f"/api/clientes/{cli}/carrito", json={"sku": sku, "cantidad": 1})
        self.http.post(f"/api/clientes/{cli}/comprar")
        datos = {"id_cliente": cli, "calificacion": 4}
        self.assertEqual(self.http.post(f"/api/productos/{sku}/resenas", json=datos).status_code, 201)
        self.assertEqual(self.http.post(f"/api/productos/{sku}/resenas", json=datos).status_code, 409)

    def test_carrito_vacio_es_422(self):
        cli = self.nuevo_cliente()
        self.assertEqual(self.http.post(f"/api/clientes/{cli}/comprar").status_code, 422)

    def test_cancelar_pedido_via_api(self):
        sku, cli = self.nuevo_producto(2), self.nuevo_cliente()
        self.http.post(f"/api/clientes/{cli}/carrito", json={"sku": sku, "cantidad": 2})
        pid = self.http.post(f"/api/clientes/{cli}/comprar").json()["id_pedido"]
        r = self.http.post(f"/api/pedidos/{pid}/cancelar")
        self.assertEqual(r.json()["estado"], "CANCELADO")
        self.assertEqual(self.http.get(f"/api/productos/{sku}").json()["stock"], 2)
        self.assertEqual(self.http.post(f"/api/pedidos/{pid}/cancelar").status_code, 409)

    def test_edicion_con_version_vieja_es_409(self):
        sku = self.nuevo_producto()
        v = self.http.get(f"/api/productos/{sku}").json()["version"]
        self.assertEqual(self.http.patch(f"/api/productos/{sku}",
                                         json={"version": v, "precio": 120}).status_code, 200)
        r = self.http.patch(f"/api/productos/{sku}", json={"version": v, "precio": 130})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["error"], "conflicto_de_version")

    def test_validaciones_422(self):
        casos = [
            ("/api/productos", {"sku": "mal sku!", "nombre": "x", "categoria": "c", "precio": 5, "stock": 1}),
            ("/api/productos", {"sku": "OK-1", "nombre": "x", "categoria": "c", "precio": -3, "stock": 1}),
            ("/api/productos", {"sku": "OK-2", "nombre": "x", "categoria": "c", "precio": 5, "stock": "mucho"}),
            ("/api/clientes", {"nombre": "Sin correo valido", "correo": "no-es-correo"}),
        ]
        for url, cuerpo in casos:
            with self.subTest(cuerpo=cuerpo):
                r = self.http.post(url, json=cuerpo)
                self.assertEqual(r.status_code, 422, r.text)
                self.assertIn("mensaje", r.json())

    def test_no_encontrado_404(self):
        self.assertEqual(self.http.get("/api/productos/NO-EXISTE").status_code, 404)
        self.assertEqual(self.http.get("/api/pedidos/999999999").status_code, 404)
        self.assertEqual(self.http.get("/api/clientes/999999999/carrito").status_code, 404)

    def test_correo_duplicado_409(self):
        c = {"nombre": "Dup", "correo": f"dup{sku_nuevo('')}@prueba.com"}
        self.assertEqual(self.http.post("/api/clientes", json=c).status_code, 201)
        self.assertEqual(self.http.post("/api/clientes", json=c).status_code, 409)

    def test_reportes_y_demo(self):
        self.assertEqual(self.http.get("/api/reportes").status_code, 200)
        self.assertTrue(self.http.post("/api/demo/concurrencia",
                                       json={"modo": "inseguro", "compradores": 4}).json()["sobreventa"])
        self.assertFalse(self.http.post("/api/demo/concurrencia",
                                        json={"modo": "seguro", "compradores": 4}).json()["sobreventa"])
        self.assertEqual(self.http.post("/api/demo/concurrencia",
                                        json={"modo": "x", "compradores": 4}).status_code, 422)

    def test_json_malformado_es_422_en_espanol(self):
        r = self.http.post("/api/clientes", content="{no es json", headers={"content-type": "application/json"})
        self.assertEqual(r.status_code, 422)
        self.assertIn("mensaje", r.json())


class TestSinConexion(unittest.TestCase):
    def test_responde_503_cuando_no_hay_bases(self):
        import os
        anterior, api.estado.tienda = api.estado.tienda, None
        guardado = {k: os.environ.pop(k, None) for k in ("PG_DSN", "MONGO_URI")}
        api.estado.ultimo_intento = 0
        try:
            http = TestClient(api.app)
            r = http.get("/api/productos")
            self.assertEqual(r.status_code, 503)
            self.assertEqual(r.json()["error"], "sin_conexion")
            self.assertEqual(http.get("/api/salud").status_code, 200)    # la salud nunca cae
        finally:
            api.estado.tienda = anterior
            for k, v in guardado.items():
                if v is not None:
                    os.environ[k] = v


if __name__ == "__main__":
    unittest.main()
