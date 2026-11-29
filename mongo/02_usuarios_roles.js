// =====================================================================
// 02_usuarios_roles.js · Roles y usuarios de MongoDB (minimo privilegio)
// Las contrasenas se leen de variables de entorno:
//   MONGO_PW_APP, MONGO_PW_REPORTES, MONGO_PW_RESPALDO
//   mongosh "<MONGO_URI_ADMIN>" mongo/02_usuarios_roles.js
// En MongoDB Atlas los usuarios se crean desde "Database Access"; este
// script aplica en un servidor propio (autogestionado) con autenticacion.
// =====================================================================
const bd = db.getSiblingDB('tienda_bda');
const pw = (n) => { const v = process.env[n];
                    if (!v) throw new Error('Falta la variable ' + n); return v; };
const recurso = (c) => ({ db: 'tienda_bda', collection: c });

function rolNuevo(nombre, privilegios) {
  if (bd.getRole(nombre)) bd.updateRole(nombre, { privileges: privilegios, roles: [] });
  else bd.createRole({ role: nombre, privileges: privilegios, roles: [] });
}
function usuarioNuevo(nombre, clave, roles) {
  if (bd.getUser(nombre)) bd.updateUser(nombre, { pwd: clave, roles: roles });
  else bd.createUser({ user: nombre, pwd: clave, roles: roles });
}

// Aplicacion: lee y escribe lo necesario, sin dropear ni crear indices.
rolNuevo('rol_app_tienda', [
  { resource: recurso('catalogo'), actions: ['find', 'insert', 'update'] },
  { resource: recurso('resenas'),  actions: ['find', 'insert', 'remove'] },  // remove: compensacion
  { resource: recurso('carritos'), actions: ['find', 'insert', 'update', 'remove'] }
]);
// Reportes: solo lectura.
rolNuevo('rol_reportes', [
  { resource: recurso('catalogo'), actions: ['find'] },
  { resource: recurso('resenas'),  actions: ['find'] }
]);

usuarioNuevo('usr_app',      pw('MONGO_PW_APP'),      [{ role: 'rol_app_tienda', db: 'tienda_bda' }]);
usuarioNuevo('usr_reportes', pw('MONGO_PW_REPORTES'), [{ role: 'rol_reportes',   db: 'tienda_bda' }]);
// Respaldo: rol integrado "read" sobre la base (suficiente para mongodump).
usuarioNuevo('usr_respaldo', pw('MONGO_PW_RESPALDO'), [{ role: 'read', db: 'tienda_bda' }]);

print('Roles y usuarios listos');
