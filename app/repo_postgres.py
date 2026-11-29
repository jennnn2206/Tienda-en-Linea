"""Repositorio PostgreSQL: transacciones, bloqueos y consultas.

Estrategia de concurrencia (ver docs/ y el PDF):
  * Compra: SELECT ... FOR UPDATE sobre los productos, SIEMPRE en el mismo
    orden (id_producto) para que dos compras no se bloqueen mutuamente
    (evita interbloqueos). Si aun asi ocurre uno, se reintenta.
  * Edicion de catalogo: bloqueo optimista con la columna "version".
  * Ultima barrera: CHECK (stock >= 0) en la propia tabla.
"""
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import psycopg
from psycopg import errors as pgerr
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool, PoolTimeout

from app.errores import (ErrorDeBaseDeDatos, ErrorDeConexion, ErrorDeValidacion,
                         ErrorDeVersion, ErrorDuplicado, ErrorNoEncontrado,
                         ErrorStockInsuficiente)

REINTENTOS = 3
CAMPOS_EDITABLES = {"nombre", "precio", "stock", "activo", "categoria"}


def crear_pool(dsn: str, maximo: int = 10) -> ConnectionPool:
    """Pool de conexiones. Falla rapido con ErrorDeConexion si no hay servidor."""
    pool = ConnectionPool(dsn, min_size=1, max_size=maximo, open=False, timeout=8,
                          kwargs={"row_factory": dict_row, "connect_timeout": 6})
    try:
        pool.open(wait=True, timeout=10)
    except PoolTimeout as e:
        pool.close()
        raise ErrorDeConexion("No se pudo conectar a PostgreSQL (revisa host, puerto, "
                              "firewall y credenciales).") from e
    return pool


def traducir(e: Exception) -> Exception:
    """Convierte errores del driver en excepciones de la aplicacion."""
    if isinstance(e, pgerr.UniqueViolation):
        return ErrorDuplicado("Ya existe un registro con ese valor unico (sku o correo).")
    if isinstance(e, pgerr.CheckViolation):
        return ErrorDeValidacion("Un dato no cumple las reglas de la base de datos.")
    if isinstance(e, pgerr.ForeignKeyViolation):
        return ErrorNoEncontrado("Hace referencia a un registro que no existe.")
    if isinstance(e, pgerr.InsufficientPrivilege):
        return ErrorDeBaseDeDatos("El usuario de la base no tiene permiso para esa operacion.")
    if isinstance(e, (psycopg.OperationalError, PoolTimeout)):
        return ErrorDeConexion("Se perdio la conexion con PostgreSQL.")
    return ErrorDeBaseDeDatos("Error en PostgreSQL: " + e.__class__.__name__)


class RepositorioPostgres:
    def __init__(self, pool: ConnectionPool, pool_reportes: ConnectionPool | None = None):
        self.pool = pool
        self.pool_reportes = pool_reportes or pool

    # ------------------------------------------------------------------
    def _ejecutar(self, funcion, *args):
        """Ejecuta una operacion traduciendo errores del driver."""
        try:
            return funcion(*args)
        except (pgerr.DeadlockDetected, pgerr.SerializationFailure):
            raise
        except psycopg.Error as e:
            raise traducir(e) from e

    def ping(self) -> bool:
        def f():
            with self.pool.connection() as c:
                c.execute("SELECT 1")
            return True
        return self._ejecutar(f)

    # ===================== CATALOGO (parte relacional) ================
    def listar_productos(self, categoria=None, skus=None, solo_activos=True):
        def f():
            sql = ("SELECT p.sku, p.nombre, c.nombre AS categoria, p.precio, p.stock, "
                   "p.activo, p.version FROM tienda.productos p "
                   "JOIN tienda.categorias c USING (id_categoria) WHERE TRUE")
            par = []
            if solo_activos:
                sql += " AND p.activo"
            if categoria:
                sql += " AND c.nombre = %s"; par.append(categoria)
            if skus is not None:
                sql += " AND p.sku = ANY(%s)"; par.append(list(skus))
            sql += " ORDER BY p.sku"
            with self.pool.connection() as c:
                return c.execute(sql, par).fetchall()
        return self._ejecutar(f)

    def obtener_producto(self, sku: str):
        def f():
            with self.pool.connection() as c:
                fila = c.execute(
                    "SELECT p.sku, p.nombre, c.nombre AS categoria, p.precio, p.stock, "
                    "p.activo, p.version FROM tienda.productos p "
                    "JOIN tienda.categorias c USING (id_categoria) WHERE p.sku = %s",
                    (sku,)).fetchone()
            if not fila:
                raise ErrorNoEncontrado(f"No existe el producto {sku}.")
            return fila
        return self._ejecutar(f)

    def listar_categorias(self):
        def f():
            with self.pool.connection() as c:
                return [r["nombre"] for r in c.execute(
                    "SELECT nombre FROM tienda.categorias ORDER BY nombre")]
        return self._ejecutar(f)

    def crear_producto(self, sku, nombre, categoria, precio, stock):
        def f():
            with self.pool.connection() as c:       # una transaccion: todo o nada
                id_cat = self._id_categoria(c, categoria)
                fila = c.execute(
                    "INSERT INTO tienda.productos (sku, nombre, id_categoria, precio, stock) "
                    "VALUES (%s,%s,%s,%s,%s) RETURNING id_producto",
                    (sku, nombre, id_cat, precio, stock)).fetchone()
                if stock:
                    c.execute("INSERT INTO tienda.auditoria_inventario "
                              "(id_producto, cambio, motivo) VALUES (%s,%s,'ALTA')",
                              (fila["id_producto"], stock))
        self._ejecutar(f)
        return self.obtener_producto(sku)

    @staticmethod
    def _id_categoria(conn, nombre):
        conn.execute("INSERT INTO tienda.categorias (nombre) VALUES (%s) "
                     "ON CONFLICT (nombre) DO NOTHING", (nombre,))
        return conn.execute("SELECT id_categoria FROM tienda.categorias WHERE nombre=%s",
                            (nombre,)).fetchone()["id_categoria"]

    def actualizar_producto(self, sku, version_esperada, cambios):
        """Edicion con bloqueo optimista: falla si alguien guardo antes que tu."""
        desconocidos = set(cambios) - CAMPOS_EDITABLES
        if desconocidos:
            raise ErrorDeValidacion("Campos no editables: " + ", ".join(sorted(desconocidos)))

        def f():
            with self.pool.connection() as c:
                actual = c.execute(
                    "SELECT id_producto, stock, version FROM tienda.productos "
                    "WHERE sku=%s FOR UPDATE", (sku,)).fetchone()
                if not actual:
                    raise ErrorNoEncontrado(f"No existe el producto {sku}.")
                if actual["version"] != version_esperada:
                    raise ErrorDeVersion(
                        "Otra persona modifico este producto mientras lo editabas. "
                        "Recarga los datos y vuelve a intentar.")
                sets, par = [], []
                for campo, valor in cambios.items():
                    if campo == "categoria":
                        sets.append("id_categoria = %s"); par.append(self._id_categoria(c, valor))
                    else:
                        sets.append(f"{campo} = %s"); par.append(valor)
                sets.append("version = version + 1")
                c.execute(f"UPDATE tienda.productos SET {', '.join(sets)} "
                          f"WHERE id_producto = %s", par + [actual["id_producto"]])
                if "stock" in cambios and cambios["stock"] != actual["stock"]:
                    c.execute("INSERT INTO tienda.auditoria_inventario "
                              "(id_producto, cambio, motivo) VALUES (%s,%s,'AJUSTE_ADMIN')",
                              (actual["id_producto"], cambios["stock"] - actual["stock"]))
        self._ejecutar(f)
        return self.obtener_producto(sku)

    # ===================== CLIENTES ====================================
    def listar_clientes(self):
        def f():
            with self.pool.connection() as c:
                return c.execute("SELECT id_cliente, nombre, correo, telefono "
                                 "FROM tienda.clientes ORDER BY id_cliente").fetchall()
        return self._ejecutar(f)

    def obtener_cliente(self, id_cliente: int):
        def f():
            with self.pool.connection() as c:
                fila = c.execute("SELECT id_cliente, nombre, correo, telefono "
                                 "FROM tienda.clientes WHERE id_cliente=%s",
                                 (id_cliente,)).fetchone()
            if not fila:
                raise ErrorNoEncontrado(f"No existe el cliente {id_cliente}.")
            return fila
        return self._ejecutar(f)

    def crear_cliente(self, nombre, correo, telefono=None):
        def f():
            with self.pool.connection() as c:
                return c.execute(
                    "INSERT INTO tienda.clientes (nombre, correo, telefono) VALUES (%s,%s,%s) "
                    "RETURNING id_cliente, nombre, correo, telefono",
                    (nombre, correo, telefono)).fetchone()
        return self._ejecutar(f)

    def cliente_compro(self, id_cliente: int, sku: str) -> bool:
        def f():
            with self.pool.connection() as c:
                return c.execute(
                    "SELECT EXISTS (SELECT 1 FROM tienda.pedidos o "
                    "JOIN tienda.detalle_pedido d USING (id_pedido) "
                    "JOIN tienda.productos p USING (id_producto) "
                    "WHERE o.id_cliente=%s AND p.sku=%s AND o.estado='CONFIRMADO') AS ok",
                    (id_cliente, sku)).fetchone()["ok"]
        return self._ejecutar(f)

    # ===================== PEDIDOS (transaccion principal) =============
    def crear_pedido(self, id_cliente: int, items: dict[str, int]):
        """items = {sku: cantidad}. Atomico: o se descuenta todo el stock y se
        registra el pedido completo, o no cambia nada."""
        if not items:
            raise ErrorDeValidacion("El pedido no tiene productos.")
        for sku, cant in items.items():
            if not isinstance(cant, int) or not 1 <= cant <= 100:
                raise ErrorDeValidacion(f"Cantidad invalida para {sku} (1 a 100).")
        for intento in range(REINTENTOS):
            try:
                return self._ejecutar(self._crear_pedido_tx, id_cliente, items)
            except (pgerr.DeadlockDetected, pgerr.SerializationFailure):
                time.sleep(0.05 * (intento + 1))
        raise ErrorDeBaseDeDatos("Demasiada concurrencia; intenta de nuevo en un momento.")

    def _crear_pedido_tx(self, id_cliente, items):
        with self.pool.connection() as conn:          # COMMIT al salir, ROLLBACK si hay excepcion
            if not conn.execute("SELECT 1 FROM tienda.clientes WHERE id_cliente=%s",
                                (id_cliente,)).fetchone():
                raise ErrorNoEncontrado(f"No existe el cliente {id_cliente}.")
            # Bloquea las filas de los productos en orden fijo (evita interbloqueos).
            filas = conn.execute(
                "SELECT id_producto, sku, nombre, precio, stock, activo "
                "FROM tienda.productos WHERE sku = ANY(%s) ORDER BY id_producto FOR UPDATE",
                (list(items),)).fetchall()
            por_sku = {f["sku"]: f for f in filas}
            for sku, cant in items.items():
                p = por_sku.get(sku)
                if not p:
                    raise ErrorNoEncontrado(f"No existe el producto {sku}.")
                if not p["activo"]:
                    raise ErrorDeValidacion(f"El producto {sku} ya no esta disponible.")
                if p["stock"] < cant:
                    raise ErrorStockInsuficiente(
                        f"Stock insuficiente de {p['nombre']}: quedan {p['stock']} y pediste {cant}.")
            total = sum(por_sku[s]["precio"] * c for s, c in items.items())
            ped = conn.execute("INSERT INTO tienda.pedidos (id_cliente, total) VALUES (%s,%s) "
                               "RETURNING id_pedido", (id_cliente, total)).fetchone()
            for p in filas:                              # mismo orden que el bloqueo
                cant = items[p["sku"]]
                conn.execute("INSERT INTO tienda.detalle_pedido "
                             "(id_pedido, id_producto, cantidad, precio_unitario) "
                             "VALUES (%s,%s,%s,%s)",
                             (ped["id_pedido"], p["id_producto"], cant, p["precio"]))
                conn.execute("UPDATE tienda.productos SET stock = stock - %s "
                             "WHERE id_producto = %s", (cant, p["id_producto"]))
                conn.execute("INSERT INTO tienda.auditoria_inventario "
                             "(id_producto, cambio, motivo, id_pedido) VALUES (%s,%s,'VENTA',%s)",
                             (p["id_producto"], -cant, ped["id_pedido"]))
        return self.obtener_pedido(ped["id_pedido"])

    def cancelar_pedido(self, id_pedido: int):
        for intento in range(REINTENTOS):
            try:
                return self._ejecutar(self._cancelar_tx, id_pedido)
            except (pgerr.DeadlockDetected, pgerr.SerializationFailure):
                time.sleep(0.05 * (intento + 1))
        raise ErrorDeBaseDeDatos("Demasiada concurrencia; intenta de nuevo en un momento.")

    def _cancelar_tx(self, id_pedido):
        with self.pool.connection() as conn:
            ped = conn.execute("SELECT estado FROM tienda.pedidos WHERE id_pedido=%s FOR UPDATE",
                               (id_pedido,)).fetchone()
            if not ped:
                raise ErrorNoEncontrado(f"No existe el pedido {id_pedido}.")
            if ped["estado"] == "CANCELADO":
                raise ErrorDuplicado("El pedido ya estaba cancelado.")
            for d in conn.execute("SELECT id_producto, cantidad FROM tienda.detalle_pedido "
                                  "WHERE id_pedido=%s ORDER BY id_producto", (id_pedido,)).fetchall():
                conn.execute("UPDATE tienda.productos SET stock = stock + %s "
                             "WHERE id_producto = %s", (d["cantidad"], d["id_producto"]))
                conn.execute("INSERT INTO tienda.auditoria_inventario "
                             "(id_producto, cambio, motivo, id_pedido) VALUES (%s,%s,'CANCELACION',%s)",
                             (d["id_producto"], d["cantidad"], id_pedido))
            conn.execute("UPDATE tienda.pedidos SET estado='CANCELADO', cancelado_en=now() "
                         "WHERE id_pedido=%s", (id_pedido,))
        return self.obtener_pedido(id_pedido)

    def obtener_pedido(self, id_pedido: int):
        def f():
            with self.pool.connection() as c:
                ped = c.execute(
                    "SELECT o.id_pedido, o.id_cliente, cl.nombre AS cliente, o.estado, "
                    "o.total, o.creado_en, o.cancelado_en FROM tienda.pedidos o "
                    "JOIN tienda.clientes cl USING (id_cliente) WHERE o.id_pedido=%s",
                    (id_pedido,)).fetchone()
                if not ped:
                    raise ErrorNoEncontrado(f"No existe el pedido {id_pedido}.")
                ped["items"] = c.execute(
                    "SELECT p.sku, p.nombre, d.cantidad, d.precio_unitario, "
                    "d.cantidad * d.precio_unitario AS subtotal "
                    "FROM tienda.detalle_pedido d JOIN tienda.productos p USING (id_producto) "
                    "WHERE d.id_pedido=%s ORDER BY p.sku", (id_pedido,)).fetchall()
                return ped
        return self._ejecutar(f)

    def listar_pedidos(self, id_cliente=None, limite=50):
        def f():
            sql = ("SELECT o.id_pedido, o.id_cliente, cl.nombre AS cliente, o.estado, o.total, "
                   "o.creado_en FROM tienda.pedidos o JOIN tienda.clientes cl USING (id_cliente)")
            par = []
            if id_cliente is not None:
                sql += " WHERE o.id_cliente = %s"; par.append(id_cliente)
            sql += " ORDER BY o.creado_en DESC LIMIT %s"; par.append(limite)
            with self.pool.connection() as c:
                return c.execute(sql, par).fetchall()
        return self._ejecutar(f)

    # ===================== REPORTES (usuario de solo lectura) =========
    def ventas_por_categoria(self):
        def f():
            with self.pool_reportes.connection() as c:
                return c.execute("SELECT categoria, unidades, ingresos "
                                 "FROM tienda.v_ventas_por_categoria ORDER BY ingresos DESC").fetchall()
        return self._ejecutar(f)

    def top_productos(self, limite=5):
        def f():
            with self.pool_reportes.connection() as c:
                return c.execute("SELECT sku, nombre, categoria, unidades, ingresos "
                                 "FROM tienda.v_ventas_por_producto "
                                 "ORDER BY unidades DESC, sku LIMIT %s", (limite,)).fetchall()
        return self._ejecutar(f)

    def auditoria(self, sku=None, limite=30):
        def f():
            sql = ("SELECT a.fecha, p.sku, a.cambio, a.motivo, a.id_pedido, a.usuario_bd "
                   "FROM tienda.auditoria_inventario a JOIN tienda.productos p USING (id_producto)")
            par = []
            if sku:
                sql += " WHERE p.sku=%s"; par.append(sku)
            sql += " ORDER BY a.fecha DESC, a.id_auditoria DESC LIMIT %s"; par.append(limite)
            with self.pool.connection() as c:
                return c.execute(sql, par).fetchall()
        return self._ejecutar(f)

    # ===================== DEMOSTRACION DE CONCURRENCIA ===============
    # Opera sobre la tabla auxiliar demo_concurrencia, nunca sobre datos reales.
    def demo_reiniciar(self, stock: int = 1):
        def f():
            with self.pool.connection() as c:
                c.execute("UPDATE tienda.demo_concurrencia SET stock=%s WHERE id=1", (stock,))
        self._ejecutar(f)

    def demo_stock(self) -> int:
        def f():
            with self.pool.connection() as c:
                return c.execute("SELECT stock FROM tienda.demo_concurrencia WHERE id=1"
                                 ).fetchone()["stock"]
        return self._ejecutar(f)

    def _demo_comprar(self, modo: str, pausa: float, barrera: threading.Barrier) -> bool:
        with self.pool.connection() as conn:
            if modo == "seguro":     # bloquea la fila: los demas esperan su turno
                stock = conn.execute("SELECT stock FROM tienda.demo_concurrencia "
                                     "WHERE id=1 FOR UPDATE").fetchone()["stock"]
            else:                    # SIN bloqueo: lectura vieja (error clasico)
                stock = conn.execute("SELECT stock FROM tienda.demo_concurrencia "
                                     "WHERE id=1").fetchone()["stock"]
            try:
                barrera.wait(timeout=2)       # todos leen antes de que alguien escriba
            except threading.BrokenBarrierError:
                pass
            if stock <= 0:
                return False
            time.sleep(pausa)
            if modo == "seguro":
                conn.execute("UPDATE tienda.demo_concurrencia SET stock = stock - 1 WHERE id=1")
            else:                    # escribe con el valor viejo: "actualizacion perdida"
                conn.execute("UPDATE tienda.demo_concurrencia SET stock = %s WHERE id=1",
                             (stock - 1,))
            return True

    def demo_concurrencia(self, modo: str, hilos: int):
        if modo not in ("seguro", "inseguro"):
            raise ErrorDeValidacion("El modo debe ser 'seguro' o 'inseguro'.")
        if not 2 <= hilos <= 8:
            raise ErrorDeValidacion("Usa entre 2 y 8 compradores simultaneos.")
        self.demo_reiniciar(1)
        # En modo seguro los hilos se serializan por el bloqueo; la barrera solo
        # se cruza cuando todos leyeron (inseguro). Se usa un tiempo de espera corto.
        barrera = threading.Barrier(hilos if modo == "inseguro" else 1)
        t0 = time.perf_counter()
        with ThreadPoolExecutor(max_workers=hilos) as ex:
            futuros = [ex.submit(self._demo_comprar, modo, 0.05, barrera) for _ in range(hilos)]
            resultados = [f.result() for f in futuros]
        vendidos = sum(resultados)
        return {"modo": modo, "compradores": hilos, "stock_inicial": 1,
                "vendidos": vendidos, "rechazados": hilos - vendidos,
                "stock_final": self.demo_stock(),
                "sobreventa": vendidos > 1,
                "milisegundos": round((time.perf_counter() - t0) * 1000)}
