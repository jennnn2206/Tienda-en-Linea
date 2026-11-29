"""Configuracion desde variables de entorno (.env). Sin credenciales en el codigo."""
import os
from dataclasses import dataclass, field
from urllib.parse import urlparse

from app.errores import ErrorDeConfiguracion

try:  # python-dotenv es opcional: si no esta, se usan las variables del sistema
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    load_dotenv = None

HOSTS_LOCALES = {"localhost", "127.0.0.1", "::1", ""}


@dataclass(frozen=True)
class Configuracion:
    pg_dsn: str = field(repr=False)                  # repr=False: no se imprime la clave
    mongo_uri: str = field(repr=False)
    mongo_db: str = "tienda_bda"
    pg_dsn_reportes: str | None = field(default=None, repr=False)
    mongo_transacciones: bool = False


def host_de(url: str) -> str:
    """Devuelve el host de una URL de conexion (sin usuario ni clave)."""
    return (urlparse(url).hostname or "").lower()


def es_remoto(url: str) -> bool:
    """True si la conexion apunta a una maquina distinta a la local."""
    return host_de(url) not in HOSTS_LOCALES


def cargar_configuracion() -> Configuracion:
    if load_dotenv:
        load_dotenv()
    faltan = [n for n in ("PG_DSN", "MONGO_URI") if not os.getenv(n)]
    if faltan:
        raise ErrorDeConfiguracion(
            "Faltan variables de entorno: " + ", ".join(faltan)
            + ". Copia .env.example como .env y llena los datos.")
    return Configuracion(
        pg_dsn=os.environ["PG_DSN"],
        mongo_uri=os.environ["MONGO_URI"],
        mongo_db=os.getenv("MONGO_DB", "tienda_bda"),
        pg_dsn_reportes=os.getenv("PG_DSN_REPORTES") or None,
        mongo_transacciones=os.getenv("MONGO_TRANSACCIONES", "false").lower() == "true",
    )
