"""API REST (FastAPI) y servidor del frontend.

Ejecutar:  uvicorn app.web.api:app --reload      (abre http://127.0.0.1:8000)
Todas las rutas de datos cuelgan de /api y responden JSON. Los errores tienen la
forma {"error": "<tipo>", "mensaje": "<texto en espanol>"}.
Las funciones son "def" (no async) porque los drivers son sincronos: FastAPI las
ejecuta en un grupo de hilos, lo que tambien permite peticiones concurrentes.
"""
import logging
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Body, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.config import cargar_configuracion
from app.conexiones import Conexiones
from app.errores import ErrorDeAplicacion, ErrorDeConexion

log = logging.getLogger("tienda")
RAIZ = Path(__file__).resolve().parents[2]
ESTATICOS = RAIZ / "web" / "static"


class Estado:
    """Conexiones compartidas; se reintentan si la base estaba caida al arrancar."""
    def __init__(self):
        self.conexiones: Conexiones | None = None
        self.tienda = None                   # las pruebas pueden inyectar uno aqui
        self.ultimo_intento = 0.0
        self.error = None
        self.candado = threading.Lock()

    def obtener(self):
        if self.tienda is not None:
            return self.tienda
        with self.candado:
            if self.tienda is None and time.monotonic() - self.ultimo_intento > 3:
                self.ultimo_intento = time.monotonic()
                try:
                    self.conexiones = Conexiones(cargar_configuracion())
                    self.tienda = self.conexiones.tienda
                    self.error = None
                except ErrorDeAplicacion as e:
                    self.error = e.mensaje
        if self.tienda is None:
            raise ErrorDeConexion(self.error or "Sin conexion con las bases de datos.")
        return self.tienda

    def cerrar(self):
        if self.conexiones:
            self.conexiones.cerrar()


estado = Estado()


@asynccontextmanager
async def ciclo_de_vida(_app):
    try:
        estado.obtener()
    except ErrorDeAplicacion:
        log.warning("Arranque sin conexion a las bases: %s", estado.error)
    yield
    estado.cerrar()


app = FastAPI(title="Tienda en linea - BDA", lifespan=ciclo_de_vida)


@app.exception_handler(ErrorDeAplicacion)
def manejar_error(_req: Request, e: ErrorDeAplicacion):
    return JSONResponse({"error": e.etiqueta, "mensaje": e.mensaje}, status_code=e.codigo_http)


@app.exception_handler(RequestValidationError)
def manejar_validacion(_req: Request, e: RequestValidationError):
    return JSONResponse({"error": "validacion",
                         "mensaje": "Los datos enviados no tienen el formato esperado."},
                        status_code=422)


def t():
    return estado.obtener()


# ---------------- salud ----------------
@app.get("/api/salud")
def salud():
    try:
        servicio = t()
    except ErrorDeConexion as e:
        return {"postgres": e.mensaje, "mongodb": e.mensaje, "remoto": {}}
    remoto = estado.conexiones.remoto if estado.conexiones else {}
    return {**servicio.salud(), "remoto": remoto}


# ---------------- catalogo ----------------
@app.get("/api/productos")
def productos(categoria: str | None = None, etiqueta: str | None = None):
    return t().listar_catalogo(categoria, etiqueta)


@app.post("/api/productos", status_code=201)
def crear_producto(datos: dict = Body(...)):
    return t().crear_producto(datos)


@app.get("/api/productos/{sku}")
def producto(sku: str):
    return t().obtener_producto(sku.upper())


@app.patch("/api/productos/{sku}")
def editar_producto(sku: str, datos: dict = Body(...)):
    return t().actualizar_producto(sku.upper(), datos)


@app.get("/api/categorias")
def categorias():
    return t().pg.listar_categorias()


@app.get("/api/productos/{sku}/resenas")
def resenas(sku: str):
    return t().listar_resenas(sku.upper())


@app.post("/api/productos/{sku}/resenas", status_code=201)
def crear_resena(sku: str, datos: dict = Body(...)):
    return t().agregar_resena(sku.upper(), datos)


# ---------------- clientes ----------------
@app.get("/api/clientes")
def clientes():
    return t().listar_clientes()


@app.post("/api/clientes", status_code=201)
def crear_cliente(datos: dict = Body(...)):
    return t().crear_cliente(datos)


# ---------------- carrito ----------------
@app.get("/api/clientes/{id_cliente}/carrito")
def ver_carrito(id_cliente: int):
    return t().ver_carrito(id_cliente)


@app.post("/api/clientes/{id_cliente}/carrito")
def agregar_carrito(id_cliente: int, datos: dict = Body(...)):
    return t().agregar_al_carrito(id_cliente, str(datos.get("sku", "")).upper(),
                                  datos.get("cantidad", 1))


@app.delete("/api/clientes/{id_cliente}/carrito/{sku}")
def quitar_carrito(id_cliente: int, sku: str):
    return t().quitar_del_carrito(id_cliente, sku.upper())


@app.delete("/api/clientes/{id_cliente}/carrito")
def vaciar_carrito(id_cliente: int):
    t().vaciar_carrito(id_cliente)
    return {"mensaje": "Carrito vaciado."}


@app.post("/api/clientes/{id_cliente}/comprar", status_code=201)
def comprar(id_cliente: int):
    return t().confirmar_compra(id_cliente)


# ---------------- pedidos ----------------
@app.get("/api/pedidos")
def pedidos(id_cliente: int | None = None):
    return t().listar_pedidos(id_cliente)


@app.get("/api/pedidos/{id_pedido}")
def pedido(id_pedido: int):
    return t().obtener_pedido(id_pedido)


@app.post("/api/pedidos/{id_pedido}/cancelar")
def cancelar(id_pedido: int):
    return t().cancelar_pedido(id_pedido)


# ---------------- reportes, auditoria y demo ----------------
@app.get("/api/reportes")
def reportes():
    return t().reportes()


@app.get("/api/auditoria")
def auditoria(sku: str | None = None):
    return t().auditoria(sku.upper() if sku else None)


@app.post("/api/demo/concurrencia")
def demo_concurrencia(datos: dict = Body(...)):
    comp = datos.get("compradores", 4)
    return t().demo(str(datos.get("modo", "")), comp if isinstance(comp, int) else 0)


# ---------------- frontend ----------------
@app.get("/", include_in_schema=False)
def inicio():
    return FileResponse(ESTATICOS / "index.html")


app.mount("/static", StaticFiles(directory=ESTATICOS), name="static")
