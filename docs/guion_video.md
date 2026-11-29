# Guion del video (≈ 8 a 10 minutos) · evidencia de funcionalidad (25 pts)

Graben pantalla con voz. Ensayen una vez. Tengan abiertas: la interfaz web, una terminal, **pgAdmin/psql** y **MongoDB Compass o Atlas**
(para mostrar los cambios dentro de cada base). Reinicien los datos de ejemplo antes de grabar.

| # | Minutos | Qué mostrar | Qué decir |
|---|---|---|---|
| 1 | 0:00–0:40 | Portada: nombre del equipo y diagrama de arquitectura | "Tienda en línea con PostgreSQL para dinero e inventario y MongoDB para catálogo flexible, reseñas y carritos." |
| 2 | 0:40–2:00 | **Funcionamiento y cambios en cada base.** Interfaz: crear producto en Administración. Luego en psql `SELECT * FROM tienda.productos WHERE sku='…'` y en Compass el documento de `catalogo` | "Precio y stock en PostgreSQL; descripción, etiquetas y atributos libres en MongoDB." |
| 3 | 2:00–3:30 | Agregar al carrito (Mongo: mostrar documento en `carritos`) → Confirmar compra → en psql: `pedidos`, `detalle_pedido`, stock descontado y `auditoria_inventario`. Carrito ya vacío en Mongo | "La compra es una transacción: se descuenta el stock y se crea el pedido o no pasa nada." |
| 4 | 3:30–4:30 | **Atomicidad:** pedido con dos productos donde uno no alcanza → error 409 y el otro producto NO cambió | "ROLLBACK: nada quedó a medias." |
| 5 | 4:30–6:00 | **Concurrencia.** Pestaña Concurrencia: modo *sin bloqueo* (sobreventa), luego *con bloqueo* (1 venta). Explicar `FOR UPDATE`. Mostrar edición simultánea con versión vieja → conflicto 409 | "Sin bloqueo todos leen stock 1 y todos venden. Con FOR UPDATE se forman en fila." |
| 6 | 6:00–7:15 | **Seguridad.** En psql como `usr_app`: `DELETE FROM tienda.pedidos` → *permission denied*; `usr_reportes` → no puede leer `clientes`; contraseña incorrecta rechazada. Mongo: usuario de solo lectura no puede insertar. Mostrar `.env` fuera de Git | "Mínimo privilegio, SCRAM, TLS y consultas parametrizadas." |
| 7 | 7:15–8:15 | **Conexión remota.** Mostrar que las URL del `.env` apuntan a un host remoto (`sslmode=require`, `mongodb+srv`) y el indicador "remoto" de la interfaz; conexión con `psql -h <host remoto>` | "La aplicación y las bases están en máquinas distintas." |
| 8 | 8:15–9:30 | **Respaldo.** Ejecutar `./respaldo/respaldo.sh`, mostrar archivos y SHA-256, copia en el servidor remoto, y `./respaldo/restaurar.sh` en una base nueva comparando conteos | "Respaldo con usuario de solo lectura, verificación de integridad y copia remota." |
| 9 | 9:30–10:00 | Cierre: reportes y quién hizo qué | "Resumen y reparto de roles." |

**Antes de grabar:** que haya al menos 3 productos con stock, 2 clientes y que `PG_DSN`/`MONGO_URI` apunten a las bases **remotas**.
