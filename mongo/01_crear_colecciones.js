// =====================================================================
// 01_crear_colecciones.js · Base NO relacional (MongoDB 6+)
//   mongosh "<MONGO_URI_ADMIN>" mongo/01_crear_colecciones.js
// Crea las colecciones con validacion de esquema ($jsonSchema) e indices.
// Es idempotente: si la coleccion existe, solo actualiza su validador.
// =====================================================================
const bd = db.getSiblingDB('tienda_bda');

function crearOActualizar(nombre, validator) {
  if (bd.getCollectionNames().includes(nombre)) {
    bd.runCommand({ collMod: nombre, validator: validator,
                    validationLevel: 'strict', validationAction: 'error' });
  } else {
    bd.createCollection(nombre, { validator: validator,
                                  validationLevel: 'strict', validationAction: 'error' });
  }
}

// ---------- catalogo: datos descriptivos y flexibles del producto -----------
// El precio y el stock NO se guardan aqui: viven en PostgreSQL (fuente de verdad).
crearOActualizar('catalogo', { $jsonSchema: {
  bsonType: 'object',
  required: ['sku', 'nombre', 'categoria', 'resumen'],
  properties: {
    sku:         { bsonType: 'string', pattern: '^[A-Z0-9-]+$' },
    nombre:      { bsonType: 'string', minLength: 1, maxLength: 120 },
    descripcion: { bsonType: 'string', maxLength: 2000 },
    categoria:   { bsonType: 'string' },
    etiquetas:   { bsonType: 'array', items: { bsonType: 'string' } },
    atributos:   { bsonType: 'object' },          // forma libre: cambia por categoria
    resumen: {                                    // calculado de forma atomica con $inc
      bsonType: 'object', required: ['total', 'suma'],
      properties: { total: { bsonType: 'int', minimum: 0 }, suma: { bsonType: 'int', minimum: 0 } }
    }
  }
}});
bd.catalogo.createIndex({ sku: 1 },       { unique: true, name: 'uq_sku' });
bd.catalogo.createIndex({ categoria: 1 }, { name: 'ix_categoria' });
bd.catalogo.createIndex({ etiquetas: 1 }, { name: 'ix_etiquetas' });   // indice multiclave

// ---------- resenas: una por cliente y producto ------------------------------
crearOActualizar('resenas', { $jsonSchema: {
  bsonType: 'object',
  required: ['sku', 'id_cliente', 'calificacion', 'fecha'],
  properties: {
    sku:          { bsonType: 'string' },
    id_cliente:   { bsonType: ['int', 'long'] },
    calificacion: { bsonType: 'int', minimum: 1, maximum: 5 },
    comentario:   { bsonType: 'string', maxLength: 1000 },
    fecha:        { bsonType: 'date' }
  }
}});
// La unicidad impide dos resenas del mismo cliente aun con peticiones simultaneas.
bd.resenas.createIndex({ sku: 1, id_cliente: 1 }, { unique: true, name: 'uq_sku_cliente' });
bd.resenas.createIndex({ sku: 1, fecha: -1 },     { name: 'ix_sku_fecha' });

// ---------- carritos: datos temporales; expiran solos a los 7 dias ----------
crearOActualizar('carritos', { $jsonSchema: {
  bsonType: 'object',
  required: ['id_cliente', 'items', 'actualizado'],
  properties: {
    id_cliente:  { bsonType: ['int', 'long'] },
    items: { bsonType: 'array', items: { bsonType: 'object', required: ['sku', 'cantidad'],
             properties: { sku: { bsonType: 'string' },
                           cantidad: { bsonType: 'int', minimum: 1, maximum: 100 } } } },
    actualizado: { bsonType: 'date' }
  }
}});
bd.carritos.createIndex({ id_cliente: 1 },  { unique: true, name: 'uq_cliente' });
bd.carritos.createIndex({ actualizado: 1 }, { expireAfterSeconds: 604800, name: 'ttl_carrito' });

print('Colecciones e indices listos en tienda_bda');
