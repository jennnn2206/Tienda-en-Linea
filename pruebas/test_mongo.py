"""Pruebas de la capa MongoDB con mongomock (simulacion en memoria).
mongomock NO aplica $jsonSchema ni TTL: eso se verifica en el servidor real."""
import unittest

import mongomock

from app.errores import ErrorDeValidacion, ErrorDuplicado, ErrorNoEncontrado
from app.repo_mongo import RepositorioMongo


def repo_nuevo():
    db = mongomock.MongoClient().tienda_bda
    db.catalogo.create_index("sku", unique=True)
    db.resenas.create_index([("sku", 1), ("id_cliente", 1)], unique=True)
    db.carritos.create_index("id_cliente", unique=True)
    return RepositorioMongo(db)


class TestMongo(unittest.TestCase):
    def setUp(self):
        self.r = repo_nuevo()
        self.r.upsert_catalogo("ELE-001", "Audifonos", "Electronica", "desc", ["audio"], {"marca": "X"})

    def test_catalogo_atributos_flexibles(self):
        self.r.upsert_catalogo("LIB-001", "Libro", "Libros", "", [], {"autor": "A", "paginas": 100})
        self.assertEqual(self.r.obtener_catalogo("LIB-001")["atributos"]["paginas"], 100)
        self.assertEqual(self.r.obtener_catalogo("ELE-001")["atributos"], {"marca": "X"})

    def test_upsert_conserva_resumen(self):
        self.r.agregar_resena("ELE-001", 1, 5)
        self.r.upsert_catalogo("ELE-001", "Audifonos v2", "Electronica")
        self.assertEqual(self.r.resumen("ELE-001")["total"], 1)

    def test_busqueda_por_etiqueta(self):
        self.assertEqual(self.r.skus_por_etiqueta("audio"), ["ELE-001"])

    def test_resena_actualiza_resumen(self):
        self.r.agregar_resena("ELE-001", 1, 5)
        res = self.r.agregar_resena("ELE-001", 2, 4)
        self.assertEqual(res, {"total": 2, "promedio": 4.5})

    def test_una_resena_por_cliente(self):
        self.r.agregar_resena("ELE-001", 1, 5)
        with self.assertRaises(ErrorDuplicado):
            self.r.agregar_resena("ELE-001", 1, 3)
        self.assertEqual(self.r.resumen("ELE-001")["total"], 1)   # el resumen no se duplico

    def test_validaciones_de_resena(self):
        for cal in (0, 6, "5", None):
            with self.subTest(cal=cal), self.assertRaises(ErrorDeValidacion):
                self.r.agregar_resena("ELE-001", 1, cal)
        with self.assertRaises(ErrorNoEncontrado):
            self.r.agregar_resena("NO-EXISTE", 1, 5)

    def test_carrito_suma_cantidades(self):
        self.r.agregar_item(7, "ELE-001", 1)
        c = self.r.agregar_item(7, "ELE-001", 2)
        self.r.agregar_item(7, "LIB-001", 1)
        items = {i["sku"]: i["cantidad"] for i in self.r.obtener_carrito(7)["items"]}
        self.assertEqual(items, {"ELE-001": 3, "LIB-001": 1})
        self.assertEqual(len(c["items"]), 1)

    def test_carrito_quitar_y_vaciar(self):
        self.r.agregar_item(7, "ELE-001", 1); self.r.agregar_item(7, "LIB-001", 1)
        self.assertEqual([i["sku"] for i in self.r.quitar_item(7, "ELE-001")["items"]], ["LIB-001"])
        self.r.vaciar_carrito(7)
        self.assertEqual(self.r.obtener_carrito(7)["items"], [])

    def test_cantidad_invalida(self):
        for cant in (0, 101, "2", 1.5):
            with self.subTest(cant=cant), self.assertRaises(ErrorDeValidacion):
                self.r.agregar_item(7, "ELE-001", cant)


if __name__ == "__main__":
    unittest.main()
