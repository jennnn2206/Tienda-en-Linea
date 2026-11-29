"""Servicio: reglas de negocio que coordinan PostgreSQL y MongoDB.

PostgreSQL es la FUENTE DE VERDAD de precio, stock, clientes y pedidos.
MongoDB guarda lo descriptivo y flexible: ficha del producto, resenas, carritos.
Las dos bases se enlazan por el sku y por id_cliente.
"""
import logging
import re

from app.errores import (ErrorDeBaseDeDatos, ErrorDeValidacion, ErrorNoEncontrado)

log = logging.getLogger("tienda")
SKU = re.compile(r"^[A-Z0-9-]{3,30}$")
CORREO = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")


def _texto(valor, campo, maximo, obligatorio=True):
    if valor is None or not str(valor).strip():
        if obligatorio:
            raise ErrorDeValidacion(f"El campo {campo} es obligatorio.")
        return ""
    valor = str(valor).strip()
    if len(valor) > maximo:
        raise ErrorDeValidacion(f"El campo {campo} admite hasta {maximo} caracteres.")
    return valor


def _entero(valor, campo, minimo, maximo):
    if isinstance(valor, bool) or not isinstance(valor, int):
        raise ErrorDeValidacion(f"{campo} debe ser un numero entero.")
    if not minimo <= valor <= maximo:
        raise ErrorDeValidacion(f"{campo} debe estar entre {minimo} y {maximo}.")
    return valor


def _precio(valor):
    try:
        v = round(float(valor), 2)
    except (TypeError, ValueError):
        raise ErrorDeValidacion("El precio debe ser un numero.")
    if not 0 < v <= 1_000_000:
        raise ErrorDeValidacion("El precio debe ser mayor que 0 y menor a 1,000,000.")
    return v


class Tienda:
    def __init__(self, pg, mongo):
        self.pg = pg          # RepositorioPostgres
        self.mongo = mongo    # RepositorioMongo

    # ---------------- salud ----------------
    def salud(self):
        estado = {}
        for nombre, repo in (("postgres", self.pg), ("mongodb", self.mongo)):
            try:
                repo.ping()
                estado[nombre] = "ok"
            except Exception as e:      # noqa: BLE001 - se informa, no se propaga
                estado[nombre] = getattr(e, "mensaje", "sin conexion")
        return estado

    # ---------------- catalogo (PG + Mongo) ----------------
    def listar_catalogo(self, categoria=None, etiqueta=None):
        skus = self.mongo.skus_por_etiqueta(etiqueta) if etiqueta else None
        filas = self.pg.listar_productos(categoria=categoria, skus=skus)
        fichas = self.mongo.catalogo_por_skus([f["sku"] for f in filas])
        return [self._unir(f, fichas.get(f["sku"])) for f in filas]

    def obtener_producto(self, sku):
        fila = self.pg.obtener_producto(sku)
        return self._unir(fila, self.mongo.obtener_catalogo(sku))

    @staticmethod
    def _unir(fila_pg, ficha):
        ficha = ficha or {}
        res = ficha.get("resumen", {"total": 0, "suma": 0})
        return {**fila_pg,
                "descripcion": ficha.get("descripcion", ""),
                "etiquetas": ficha.get("etiquetas", []),
                "atributos": ficha.get("atributos", {}),
                "resenas": res["total"],
                "promedio": round(res["suma"] / res["total"], 2) if res["total"] else None}

    def crear_producto(self, d):
        sku = _texto(d.get("sku"), "sku", 30).upper()
        if not SKU.match(sku):
            raise ErrorDeValidacion("El SKU usa letras mayusculas, numeros y guion (3 a 30).")
        nombre = _texto(d.get("nombre"), "nombre", 120)
        categoria = _texto(d.get("categoria"), "categoria", 60)
        precio = _precio(d.get("precio"))
        stock = _entero(d.get("stock", 0), "El stock", 0, 100000)
        etiquetas = [_texto(e, "etiqueta", 30) for e in (d.get("etiquetas") or [])][:10]
        atributos = d.get("atributos") or {}
        if not isinstance(atributos, dict):
            raise ErrorDeValidacion("Los atributos deben ser un objeto.")
        self.pg.crear_producto(sku, nombre, categoria, precio, stock)
        try:
            self.mongo.upsert_catalogo(sku, nombre, categoria,
                                       _texto(d.get("descripcion"), "descripcion", 2000, False),
                                       etiquetas, atributos)
        except Exception as e:           # compensacion: no dejar un producto "a medias"
            log.error("Fallo MongoDB al crear %s; se desactiva en PostgreSQL", sku)
            actual = self.pg.obtener_producto(sku)
            self.pg.actualizar_producto(sku, actual["version"], {"activo": False})
            raise ErrorDeBaseDeDatos("No se pudo guardar la ficha en MongoDB; "
                                     "el producto quedo desactivado.") from e
        return self.obtener_producto(sku)

    def actualizar_producto(self, sku, d):
        if "version" not in d:
            raise ErrorDeValidacion("Falta la version del producto (para evitar pisar cambios).")
        version = _entero(d["version"], "La version", 1, 10**9)
        cambios = {}
        if "nombre" in d:     cambios["nombre"] = _texto(d["nombre"], "nombre", 120)
        if "precio" in d:     cambios["precio"] = _precio(d["precio"])
        if "stock" in d:      cambios["stock"] = _entero(d["stock"], "El stock", 0, 100000)
        if "activo" in d:     cambios["activo"] = bool(d["activo"])
        if "categoria" in d:  cambios["categoria"] = _texto(d["categoria"], "categoria", 60)
        if cambios:
            self.pg.actualizar_producto(sku, version, cambios)
        actual = self.pg.obtener_producto(sku)
        ficha = self.mongo.obtener_catalogo(sku) or {}
        if any(k in d for k in ("nombre", "categoria", "descripcion", "etiquetas", "atributos")):
            self.mongo.upsert_catalogo(
                sku, actual["nombre"], actual["categoria"],
                _texto(d["descripcion"], "descripcion", 2000, False) if "descripcion" in d
                else ficha.get("descripcion", ""),
                d["etiquetas"] if "etiquetas" in d else ficha.get("etiquetas", []),
                d["atributos"] if "atributos" in d else ficha.get("atributos", {}))
        return self.obtener_producto(sku)

    # ---------------- clientes ----------------
    def listar_clientes(self):
        return self.pg.listar_clientes()

    def crear_cliente(self, d):
        nombre = _texto(d.get("nombre"), "nombre", 100)
        correo = _texto(d.get("correo"), "correo", 150).lower()
        if not CORREO.match(correo):
            raise ErrorDeValidacion("El correo no tiene un formato valido.")
        tel = _texto(d.get("telefono"), "telefono", 20, False) or None
        return self.pg.crear_cliente(nombre, correo, tel)

    # ---------------- carrito (Mongo) + precios (PG) ----------------
    def ver_carrito(self, id_cliente):
        self.pg.obtener_cliente(id_cliente)
        cart = self.mongo.obtener_carrito(id_cliente)
        precios = {p["sku"]: p for p in self.pg.listar_productos(
            skus=[i["sku"] for i in cart["items"]], solo_activos=False)}
        items, total = [], 0
        for i in cart["items"]:
            p = precios.get(i["sku"])
            if not p:
                continue
            sub = p["precio"] * i["cantidad"]
            total += sub
            items.append({"sku": i["sku"], "nombre": p["nombre"], "cantidad": i["cantidad"],
                          "precio": p["precio"], "subtotal": sub, "stock": p["stock"]})
        return {"id_cliente": id_cliente, "items": items, "total": total}

    def agregar_al_carrito(self, id_cliente, sku, cantidad):
        self.pg.obtener_cliente(id_cliente)
        prod = self.pg.obtener_producto(sku)
        if not prod["activo"]:
            raise ErrorDeValidacion("Ese producto ya no esta disponible.")
        self.mongo.agregar_item(id_cliente, sku, cantidad)
        return self.ver_carrito(id_cliente)

    def quitar_del_carrito(self, id_cliente, sku):
        self.pg.obtener_cliente(id_cliente)
        self.mongo.quitar_item(id_cliente, sku)
        return self.ver_carrito(id_cliente)

    def vaciar_carrito(self, id_cliente):
        self.pg.obtener_cliente(id_cliente)
        self.mongo.vaciar_carrito(id_cliente)

    def confirmar_compra(self, id_cliente):
        """Transaccion en PostgreSQL; el carrito (Mongo) se vacia despues."""
        self.pg.obtener_cliente(id_cliente)
        items = {i["sku"]: i["cantidad"] for i in self.mongo.obtener_carrito(id_cliente)["items"]}
        if not items:
            raise ErrorDeValidacion("El carrito esta vacio.")
        pedido = self.pg.crear_pedido(id_cliente, items)
        try:
            self.mongo.vaciar_carrito(id_cliente)
            pedido["advertencia"] = None
        except Exception:                # el pedido ya es firme; solo se avisa
            log.exception("No se pudo vaciar el carrito del cliente %s", id_cliente)
            pedido["advertencia"] = "El pedido se registro, pero no se pudo vaciar el carrito."
        return pedido

    # ---------------- pedidos ----------------
    def listar_pedidos(self, id_cliente=None):
        return self.pg.listar_pedidos(id_cliente)

    def obtener_pedido(self, id_pedido):
        return self.pg.obtener_pedido(id_pedido)

    def cancelar_pedido(self, id_pedido):
        return self.pg.cancelar_pedido(id_pedido)

    # ---------------- resenas (Mongo, validadas contra PG) ----------------
    def agregar_resena(self, sku, d):
        id_cliente = _entero(d.get("id_cliente"), "El cliente", 1, 10**12)
        cal = _entero(d.get("calificacion"), "La calificacion", 1, 5)
        self.pg.obtener_cliente(id_cliente)
        self.pg.obtener_producto(sku)
        if not self.pg.cliente_compro(id_cliente, sku):
            raise ErrorDeValidacion("Solo puedes resenar productos que hayas comprado.")
        return self.mongo.agregar_resena(sku, id_cliente, cal, _texto(d.get("comentario"),
                                                                     "comentario", 1000, False))

    def listar_resenas(self, sku):
        self.pg.obtener_producto(sku)
        return self.mongo.listar_resenas(sku)

    # ---------------- reportes y demo ----------------
    def reportes(self):
        return {"ventas_por_categoria": self.pg.ventas_por_categoria(),
                "top_productos": self.pg.top_productos(5)}

    def auditoria(self, sku=None):
        return self.pg.auditoria(sku)

    def demo(self, modo, compradores):
        return self.pg.demo_concurrencia(modo, compradores)
