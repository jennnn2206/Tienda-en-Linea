"""Excepciones propias de la aplicacion. Cada una conoce su codigo HTTP."""


class ErrorDeAplicacion(Exception):
    codigo_http = 500
    etiqueta = "error"

    def __init__(self, mensaje: str):
        super().__init__(mensaje)
        self.mensaje = mensaje


class ErrorDeValidacion(ErrorDeAplicacion):
    codigo_http = 422
    etiqueta = "validacion"


class ErrorNoEncontrado(ErrorDeAplicacion):
    codigo_http = 404
    etiqueta = "no_encontrado"


class ErrorDuplicado(ErrorDeAplicacion):
    codigo_http = 409
    etiqueta = "duplicado"


class ErrorStockInsuficiente(ErrorDeAplicacion):
    """Compra imposible porque otra persona se llevo la existencia."""
    codigo_http = 409
    etiqueta = "stock_insuficiente"


class ErrorDeVersion(ErrorDeAplicacion):
    """Bloqueo optimista: el registro cambio mientras se editaba."""
    codigo_http = 409
    etiqueta = "conflicto_de_version"


class ErrorDeConexion(ErrorDeAplicacion):
    codigo_http = 503
    etiqueta = "sin_conexion"


class ErrorDeBaseDeDatos(ErrorDeAplicacion):
    codigo_http = 500
    etiqueta = "error_de_base_de_datos"


class ErrorDeConfiguracion(ErrorDeAplicacion):
    codigo_http = 500
    etiqueta = "configuracion"
