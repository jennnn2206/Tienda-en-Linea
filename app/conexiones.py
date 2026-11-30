"""Abre las conexiones a las dos bases y arma el servicio."""
from pymongo import MongoClient

from app.config import Configuracion, es_remoto
from app.errores import ErrorDeConexion
from app.repo_mongo import RepositorioMongo
from app.repo_postgres import RepositorioPostgres, crear_pool
from app.servicio import Tienda


class Conexiones:
    """Agrupa pools/clientes para poder cerrarlos de forma ordenada."""

    def __init__(self, cfg: Configuracion):
        self.cfg = cfg
        self.pool = crear_pool(cfg.pg_dsn)
        self.pool_reportes = crear_pool(cfg.pg_dsn_reportes, 4) if cfg.pg_dsn_reportes else None
        self.cliente = None
        try:
            # Con mongodb+srv el constructor ya consulta el DNS y puede fallar aqui mismo.
            self.cliente = MongoClient(cfg.mongo_uri, serverSelectionTimeoutMS=6000, appname="tienda_bda")
            self.cliente.admin.command("ping")
        except Exception as e:
            self.cerrar()
            raise ErrorDeConexion("No se pudo conectar a MongoDB (revisa la URI, la "
                                  "lista de IP permitidas y las credenciales).") from e
        self.tienda = Tienda(
            RepositorioPostgres(self.pool, self.pool_reportes),
            RepositorioMongo(self.cliente[cfg.mongo_db], self.cliente, cfg.mongo_transacciones))
        self.remoto = {"postgres": es_remoto(cfg.pg_dsn), "mongodb": es_remoto(cfg.mongo_uri)}

    def cerrar(self):
        for pool in (getattr(self, "pool", None), getattr(self, "pool_reportes", None)):
            if pool:
                pool.close()
        if getattr(self, "cliente", None):
            self.cliente.close()