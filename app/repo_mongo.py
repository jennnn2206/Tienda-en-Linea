"""Repositorio MongoDB: catalogo flexible, resenas y carritos.

Concurrencia en MongoDB:
  * Cada operacion sobre UN documento es atomica ($inc, $push, upsert).
  * La unicidad (sku, id_cliente) en resenas se garantiza con un indice unico.
  * El resumen de calificaciones se actualiza con $inc: dos resenas simultaneas
    nunca se pisan (no hay "leer, sumar y escribir").
"""
from datetime import datetime, timezone

from pymongo import ReturnDocument
from pymongo.errors import (ConnectionFailure, DuplicateKeyError, OperationFailure,
                            PyMongoError, ServerSelectionTimeoutError)

from app.errores import (ErrorDeBaseDeDatos, ErrorDeConexion, ErrorDeValidacion,
                         ErrorDuplicado, ErrorNoEncontrado)


def ahora():
    return datetime.now(timezone.utc)


def traducir(e: Exception) -> Exception:
    if isinstance(e, DuplicateKeyError):
        return ErrorDuplicado("Ya existe un documento con ese valor unico.")
    if isinstance(e, (ServerSelectionTimeoutError, ConnectionFailure)):
        return ErrorDeConexion("No se pudo conectar a MongoDB.")
    if isinstance(e, OperationFailure) and e.code == 121:     # fallo de $jsonSchema
        return ErrorDeValidacion("El documento no cumple el esquema de la coleccion.")
    return ErrorDeBaseDeDatos("Error en MongoDB: " + e.__class__.__name__)


class RepositorioMongo:
    def __init__(self, db, cliente=None, usar_transacciones: bool = False):
        self.db = db
        self.cliente = cliente
        self.usar_transacciones = usar_transacciones

    def _con_errores(self, f, *a):
        try:
            return f(*a)
        except PyMongoError as e:
            raise traducir(e) from e

    def ping(self) -> bool:
        return self._con_errores(lambda: bool(self.db.command("ping")))

    # ===================== CATALOGO ===================================
    @staticmethod
    def _limpio(doc):
        if doc:
            doc.pop("_id", None)
        return doc

    def upsert_catalogo(self, sku, nombre, categoria, descripcion="", etiquetas=None, atributos=None):
        def f():
            doc = self.db.catalogo.find_one_and_update(
                {"sku": sku},
                {"$set": {"nombre": nombre, "categoria": categoria, "descripcion": descripcion,
                          "etiquetas": etiquetas or [], "atributos": atributos or {}},
                 "$setOnInsert": {"resumen": {"total": 0, "suma": 0}}},
                upsert=True, return_document=ReturnDocument.AFTER)
            return self._limpio(doc)
        return self._con_errores(f)

    def obtener_catalogo(self, sku):
        return self._con_errores(lambda: self._limpio(self.db.catalogo.find_one({"sku": sku})))

    def catalogo_por_skus(self, skus):
        def f():
            return {d["sku"]: self._limpio(d)
                    for d in self.db.catalogo.find({"sku": {"$in": list(skus)}})}
        return self._con_errores(f)

    def skus_por_etiqueta(self, etiqueta):
        return self._con_errores(lambda: [d["sku"] for d in
                                          self.db.catalogo.find({"etiquetas": etiqueta}, {"sku": 1})])

    def etiquetas(self):
        return self._con_errores(lambda: sorted(self.db.catalogo.distinct("etiquetas")))

    # ===================== RESENAS ====================================
    def agregar_resena(self, sku, id_cliente, calificacion, comentario=""):
        if not isinstance(calificacion, int) or not 1 <= calificacion <= 5:
            raise ErrorDeValidacion("La calificacion debe ser un entero de 1 a 5.")
        if len(comentario) > 1000:
            raise ErrorDeValidacion("El comentario admite hasta 1000 caracteres.")
        if self.obtener_catalogo(sku) is None:
            raise ErrorNoEncontrado(f"El producto {sku} no esta en el catalogo.")
        resena = {"sku": sku, "id_cliente": id_cliente, "calificacion": calificacion,
                  "comentario": comentario.strip(), "fecha": ahora()}

        def con_transaccion():
            with self.cliente.start_session() as s:
                def cuerpo(sesion):
                    self.db.resenas.insert_one(dict(resena), session=sesion)
                    self.db.catalogo.update_one(
                        {"sku": sku},
                        {"$inc": {"resumen.total": 1, "resumen.suma": calificacion}}, session=sesion)
                s.with_transaction(cuerpo)

        def con_compensacion():
            self.db.resenas.insert_one(dict(resena))           # la unicidad frena duplicados
            try:
                self.db.catalogo.update_one(
                    {"sku": sku}, {"$inc": {"resumen.total": 1, "resumen.suma": calificacion}})
            except PyMongoError:
                self.db.resenas.delete_one({"sku": sku, "id_cliente": id_cliente})   # deshacer
                raise

        self._con_errores(con_transaccion if (self.usar_transacciones and self.cliente)
                          else con_compensacion)
        return self.resumen(sku)

    def listar_resenas(self, sku, limite=20):
        def f():
            return [self._limpio(d) for d in
                    self.db.resenas.find({"sku": sku}).sort("fecha", -1).limit(limite)]
        return self._con_errores(f)

    def resumen(self, sku):
        doc = self.obtener_catalogo(sku)
        if not doc:
            raise ErrorNoEncontrado(f"El producto {sku} no esta en el catalogo.")
        total, suma = doc["resumen"]["total"], doc["resumen"]["suma"]
        return {"total": total, "promedio": round(suma / total, 2) if total else None}

    # ===================== CARRITOS ===================================
    def obtener_carrito(self, id_cliente):
        doc = self._con_errores(lambda: self.db.carritos.find_one({"id_cliente": id_cliente}))
        return self._limpio(doc) or {"id_cliente": id_cliente, "items": []}

    def agregar_item(self, id_cliente, sku, cantidad):
        if not isinstance(cantidad, int) or not 1 <= cantidad <= 100:
            raise ErrorDeValidacion("La cantidad debe ser un entero de 1 a 100.")

        def f():
            for _ in range(2):          # un reintento si dos peticiones crean el carrito a la vez
                r = self.db.carritos.update_one(
                    {"id_cliente": id_cliente, "items.sku": sku},
                    {"$inc": {"items.$.cantidad": cantidad}, "$set": {"actualizado": ahora()}})
                if r.matched_count:
                    return
                try:
                    self.db.carritos.update_one(
                        {"id_cliente": id_cliente, "items.sku": {"$ne": sku}},
                        {"$push": {"items": {"sku": sku, "cantidad": cantidad}},
                         "$set": {"actualizado": ahora()}}, upsert=True)
                    return
                except DuplicateKeyError:
                    continue
        self._con_errores(f)
        return self.obtener_carrito(id_cliente)

    def quitar_item(self, id_cliente, sku):
        self._con_errores(lambda: self.db.carritos.update_one(
            {"id_cliente": id_cliente},
            {"$pull": {"items": {"sku": sku}}, "$set": {"actualizado": ahora()}}))
        return self.obtener_carrito(id_cliente)

    def vaciar_carrito(self, id_cliente):
        self._con_errores(lambda: self.db.carritos.delete_one({"id_cliente": id_cliente}))
