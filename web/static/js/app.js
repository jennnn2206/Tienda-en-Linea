/* Frontend de la tienda. Sin frameworks y SIN innerHTML: todo el texto que viene
   de las bases de datos se inserta con textContent, asi no puede ejecutarse como codigo (XSS). */
"use strict";

const $ = (id) => document.getElementById(id);
const dinero = (n) => new Intl.NumberFormat("es-MX", { style: "currency", currency: "MXN" }).format(n);
const fecha = (s) => s ? new Date(s).toLocaleString("es-MX", { dateStyle: "short", timeStyle: "short" }) : "";

/* Crea un elemento: h("div", {class:"x", onclick: fn}, "texto", otroNodo) */
function h(etiqueta, props = {}, ...hijos) {
  const el = document.createElement(etiqueta);
  for (const [k, v] of Object.entries(props)) {
    if (v === false || v == null) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const hijo of hijos.flat()) {
    if (hijo == null || hijo === false) continue;
    el.append(hijo instanceof Node ? hijo : document.createTextNode(String(hijo)));
  }
  return el;
}
const vaciar = (el) => el.replaceChildren();

/* ---------- Avisos ---------- */
function aviso(texto, tipo = "ok") {
  const a = h("div", { class: "aviso " + tipo, role: tipo === "error" ? "alert" : "status" }, texto);
  $("avisos").append(a);
  setTimeout(() => a.remove(), tipo === "error" ? 7000 : 3500);
}

/* ---------- Llamadas a la API ---------- */
async function api(metodo, ruta, cuerpo) {
  let r;
  try {
    r = await fetch("/api" + ruta, {
      method: metodo,
      headers: cuerpo ? { "Content-Type": "application/json" } : undefined,
      body: cuerpo ? JSON.stringify(cuerpo) : undefined,
    });
  } catch { throw new Error("No se pudo contactar al servidor."); }
  const datos = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(datos.mensaje || "Error inesperado."), { codigo: r.status });
  return datos;
}
/* Ejecuta una accion y muestra el error en un aviso en lugar de romper la pagina. */
async function intentar(fn, exito) {
  try { const r = await fn(); if (exito) aviso(exito); return r; }
  catch (e) { aviso(e.message, "error"); return null; }
}

/* ---------- Estado ---------- */
const estado = { clientes: [], productos: [], cliente: null };

/* ---------- Navegacion ---------- */
const cargadores = { catalogo: cargarCatalogo, carrito: cargarCarrito, pedidos: cargarPedidos,
                     admin: cargarAdmin, reportes: cargarReportes, concurrencia: () => {} };
function mostrar(seccion) {
  document.querySelectorAll("#menu button").forEach((b) =>
    b.setAttribute("aria-selected", String(b.dataset.seccion === seccion)));
  document.querySelectorAll("main > section").forEach((s) => { s.hidden = s.id !== seccion; });
  cargadores[seccion]();
}
$("menu").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-seccion]"); if (b) mostrar(b.dataset.seccion);
});
$("menu").addEventListener("keydown", (e) => {          // flechas entre pestanas
  const tabs = [...document.querySelectorAll("#menu button")];
  const i = tabs.indexOf(document.activeElement);
  if (i < 0 || !["ArrowRight", "ArrowLeft"].includes(e.key)) return;
  const sig = tabs[(i + (e.key === "ArrowRight" ? 1 : tabs.length - 1)) % tabs.length];
  sig.focus(); mostrar(sig.dataset.seccion);
});

/* ---------- Tablas ---------- */
function tabla(columnas, filas, vacio = "Sin resultados.") {
  if (!filas.length) return h("div", { class: "vacio" }, vacio);
  return h("table", {},
    h("thead", {}, h("tr", {}, columnas.map((c) => h("th", { class: c.num ? "num" : "" }, c.titulo)))),
    h("tbody", {}, filas.map((f) =>
      h("tr", {}, columnas.map((c) => h("td", { class: c.num ? "num" : "" }, c.celda(f)))))));
}

/* ---------- Salud y clientes ---------- */
async function cargarSalud() {
  const s = await api("GET", "/salud").catch(() => null);
  const caja = $("salud"); vaciar(caja);
  if (!s) { caja.append(h("span", {}, "Sin conexión con el servidor")); return; }
  for (const [clave, nombre] of [["postgres", "PostgreSQL"], ["mongodb", "MongoDB"]]) {
    const ok = s[clave] === "ok";
    const lugar = s.remoto && clave in s.remoto ? (s.remoto[clave] ? " · remoto" : " · local") : "";
    caja.append(h("span", { title: ok ? "Conectado" : String(s[clave]) },
      h("span", { class: "punto " + (ok ? "ok" : "mal") }), nombre + (ok ? lugar : " · sin conexión")));
  }
}
async function cargarClientes() {
  estado.clientes = await api("GET", "/clientes");
  const sel = $("cliente"); vaciar(sel);
  for (const c of estado.clientes) sel.append(h("option", { value: c.id_cliente }, c.nombre));
  if (estado.clientes.length) {
    sel.value = estado.cliente && estado.clientes.some((c) => c.id_cliente === estado.cliente)
      ? estado.cliente : estado.clientes[0].id_cliente;
    estado.cliente = Number(sel.value);
  }
}
$("cliente").addEventListener("change", (e) => {
  estado.cliente = Number(e.target.value);
  const activa = document.querySelector("#menu [aria-selected=true]").dataset.seccion;
  cargadores[activa]();
  contarCarrito();
});
async function contarCarrito() {
  const ins = $("contador");
  if (!estado.cliente) { ins.hidden = true; return; }
  const c = await api("GET", `/clientes/${estado.cliente}/carrito`).catch(() => null);
  const n = c ? c.items.reduce((a, i) => a + i.cantidad, 0) : 0;
  ins.textContent = n; ins.hidden = n === 0;
}

/* ---------- Catalogo ---------- */
async function cargarCatalogo() {
  const cat = $("f-categoria").value, etq = $("f-etiqueta").value;
  const q = new URLSearchParams(); if (cat) q.set("categoria", cat); if (etq) q.set("etiqueta", etq);
  const datos = await intentar(() => api("GET", "/productos" + (q.size ? "?" + q : "")));
  if (!datos) return;
  estado.productos = datos;
  dibujarCatalogo();
}
async function cargarFiltros() {
  const cats = await api("GET", "/categorias").catch(() => []);
  const sel = $("f-categoria"), previo = sel.value; vaciar(sel);
  sel.append(h("option", { value: "" }, "Todas"), ...cats.map((c) => h("option", { value: c }, c)));
  sel.value = previo;
  const lista = $("lista-categorias"); vaciar(lista);
  cats.forEach((c) => lista.append(h("option", { value: c })));
  const todos = await api("GET", "/productos").catch(() => []);
  const etqs = [...new Set(todos.flatMap((p) => p.etiquetas))].sort();
  const se = $("f-etiqueta"), pe = se.value; vaciar(se);
  se.append(h("option", { value: "" }, "Todas"), ...etqs.map((x) => h("option", { value: x }, x)));
  se.value = pe;
}
function estrellas(p) {
  if (!p.resenas) return h("span", { class: "nota" }, "Sin reseñas");
  return h("span", { class: "estrellas", title: `${p.promedio} de 5` },
    "★".repeat(Math.round(p.promedio)) + "☆".repeat(5 - Math.round(p.promedio)),
    ` ${p.promedio} (${p.resenas})`);
}
function dibujarCatalogo() {
  const texto = $("f-texto").value.trim().toLowerCase();
  const lista = estado.productos.filter((p) =>
    !texto || p.nombre.toLowerCase().includes(texto) || p.sku.toLowerCase().includes(texto));
  const rejilla = $("rejilla"); vaciar(rejilla);
  if (!lista.length) { rejilla.append(h("div", { class: "vacio" }, "No hay productos con ese filtro.")); return; }
  for (const p of lista) {
    const claseStock = p.stock === 0 ? "stock-cero" : p.stock <= 5 ? "stock-bajo" : "stock-ok";
    const cant = h("input", { type: "number", min: 1, max: Math.max(p.stock, 1), value: 1,
                              "aria-label": "Cantidad de " + p.nombre });
    rejilla.append(h("article", { class: "tarjeta" },
      h("span", { class: "sku" }, p.sku + " · " + p.categoria),
      h("h3", {}, p.nombre),
      h("div", { class: "precio" }, dinero(p.precio)),
      h("div", { class: claseStock }, p.stock === 0 ? "Agotado" : `Disponibles: ${p.stock}`),
      estrellas(p),
      h("p", { class: "nota" }, p.descripcion),
      h("div", {}, p.etiquetas.map((e) => h("span", { class: "etq" }, e))),
      h("ul", { class: "atributos" }, Object.entries(p.atributos).map(([k, v]) =>
        h("li", {}, `${k}: ${Array.isArray(v) ? v.join(", ") : v}`))),
      h("div", { class: "compra" }, cant,
        h("button", { class: "primario", disabled: p.stock === 0, onclick: () => agregarAlCarrito(p.sku, cant) }, "Agregar"),
        h("button", { class: "secundario", onclick: () => abrirResenas(p) }, "Reseñas"))));
  }
}
["f-categoria", "f-etiqueta"].forEach((id) => $(id).addEventListener("change", cargarCatalogo));
$("f-texto").addEventListener("input", dibujarCatalogo);

async function agregarAlCarrito(sku, input) {
  const r = await intentar(() => api("POST", `/clientes/${estado.cliente}/carrito`,
    { sku, cantidad: Number(input.value) }), "Agregado al carrito");
  if (r) contarCarrito();
}

/* ---------- Dialogo ---------- */
function abrirDialogo(...nodos) {
  const c = $("dialogo-contenido"); vaciar(c);
  c.append(...nodos.flat().filter((n) => n != null && n !== false));   // aplana arreglos y omite vacios
  if (!$("dialogo").open) $("dialogo").showModal();
}
$("dialogo-cerrar").addEventListener("click", () => $("dialogo").close());

async function abrirResenas(p) {
  const lista = await intentar(() => api("GET", `/productos/${p.sku}/resenas`)) || [];
  const cal = h("select", { id: "r-cal", "aria-label": "Calificación" },
    [5, 4, 3, 2, 1].map((n) => h("option", { value: n }, `${n} ★`)));
  const com = h("textarea", { rows: 2, maxlength: 1000, "aria-label": "Comentario", placeholder: "Comentario (opcional)" });
  const nombre = (id) => (estado.clientes.find((c) => c.id_cliente === id) || {}).nombre || "Cliente " + id;
  abrirDialogo(
    h("h2", {}, "Reseñas · " + p.nombre),
    h("p", { class: "nota" }, "Se guardan en MongoDB. Solo puede reseñar quien haya comprado el producto (se verifica en PostgreSQL)."),
    lista.length ? lista.map((r) => h("div", { class: "resena" },
      h("span", { class: "estrellas" }, "★".repeat(r.calificacion)), ` ${nombre(r.id_cliente)} · ${fecha(r.fecha)}`,
      h("div", {}, r.comentario))) : h("div", { class: "vacio" }, "Aún no hay reseñas."),
    h("h3", {}, "Escribir reseña como " + nombre(estado.cliente)), cal, com,
    h("div", { class: "acciones" }, h("button", { class: "primario", onclick: async () => {
      const ok = await intentar(() => api("POST", `/productos/${p.sku}/resenas`,
        { id_cliente: estado.cliente, calificacion: Number(cal.value), comentario: com.value }), "Reseña guardada");
      if (ok) { $("dialogo").close(); cargarCatalogo(); }
    } }, "Publicar")));
}

/* ---------- Carrito ---------- */
async function cargarCarrito() {
  const caja = $("carrito-contenido"); vaciar(caja);
  if (!estado.cliente) { caja.append(h("div", { class: "vacio" }, "Primero crea un cliente.")); return; }
  const c = await intentar(() => api("GET", `/clientes/${estado.cliente}/carrito`)); if (!c) return;
  caja.append(tabla([
    { titulo: "Producto", celda: (i) => `${i.nombre} (${i.sku})` },
    { titulo: "Cantidad", num: true, celda: (i) => i.cantidad },
    { titulo: "Precio", num: true, celda: (i) => dinero(i.precio) },
    { titulo: "Subtotal", num: true, celda: (i) => dinero(i.subtotal) },
    { titulo: "", celda: (i) => h("button", { class: "peligro", onclick: async () => {
        await intentar(() => api("DELETE", `/clientes/${estado.cliente}/carrito/${i.sku}`)); cargarCarrito(); contarCarrito(); } }, "Quitar") },
  ], c.items, "El carrito está vacío."));
  if (c.items.length) caja.append(h("p", { class: "precio" }, "Total: " + dinero(c.total)));
  $("btn-comprar").disabled = $("btn-vaciar").disabled = !c.items.length;
}
$("btn-comprar").addEventListener("click", async () => {
  const p = await intentar(() => api("POST", `/clientes/${estado.cliente}/comprar`),
    "Compra confirmada");
  if (p) { if (p.advertencia) aviso(p.advertencia, "error"); cargarCarrito(); contarCarrito(); }
  else cargarCarrito();
});
$("btn-vaciar").addEventListener("click", async () => {
  await intentar(() => api("DELETE", `/clientes/${estado.cliente}/carrito`), "Carrito vaciado");
  cargarCarrito(); contarCarrito();
});

/* ---------- Pedidos ---------- */
async function cargarPedidos() {
  const caja = $("pedidos-contenido"); vaciar(caja);
  const todos = $("todos-pedidos").checked;
  const lista = await intentar(() => api("GET", "/pedidos" + (todos || !estado.cliente ? "" : "?id_cliente=" + estado.cliente)));
  if (!lista) return;
  caja.append(tabla([
    { titulo: "No.", num: true, celda: (p) => p.id_pedido },
    { titulo: "Cliente", celda: (p) => p.cliente },
    { titulo: "Fecha", celda: (p) => fecha(p.creado_en) },
    { titulo: "Estado", celda: (p) => h("span", { class: "estado-pedido " + p.estado }, p.estado) },
    { titulo: "Total", num: true, celda: (p) => dinero(p.total) },
    { titulo: "", celda: (p) => h("button", { class: "secundario", onclick: () => detallePedido(p.id_pedido) }, "Detalle") },
  ], lista, "Todavía no hay pedidos."));
}
$("todos-pedidos").addEventListener("change", cargarPedidos);
async function detallePedido(id) {
  const p = await intentar(() => api("GET", "/pedidos/" + id)); if (!p) return;
  abrirDialogo(
    h("h2", {}, `Pedido ${p.id_pedido} · ${p.estado}`),
    h("p", { class: "nota" }, `${p.cliente} · ${fecha(p.creado_en)}`),
    tabla([{ titulo: "Producto", celda: (i) => i.nombre }, { titulo: "Cant.", num: true, celda: (i) => i.cantidad },
           { titulo: "Precio", num: true, celda: (i) => dinero(i.precio_unitario) },
           { titulo: "Subtotal", num: true, celda: (i) => dinero(i.subtotal) }], p.items),
    h("p", { class: "precio" }, "Total: " + dinero(p.total)),
    p.estado === "CONFIRMADO" ? h("button", { class: "peligro", onclick: async () => {
      const r = await intentar(() => api("POST", `/pedidos/${p.id_pedido}/cancelar`), "Pedido cancelado y stock devuelto");
      if (r) { $("dialogo").close(); cargarPedidos(); }
    } }, "Cancelar pedido") : null);
}

/* ---------- Administracion ---------- */
let editando = null;
async function cargarAdmin() {
  await cargarFiltros();
  const todos = await api("GET", "/productos").catch(() => []);
  const sel = $("p-editar"); vaciar(sel);
  sel.append(h("option", { value: "" }, "— Crear uno nuevo —"),
             ...todos.map((p) => h("option", { value: p.sku }, `${p.sku} · ${p.nombre}`)));
  sel.value = editando ? editando.sku : "";
}
function limpiarFormulario() {
  editando = null; $("form-producto").reset(); $("p-sku").disabled = false;
  $("titulo-producto").textContent = "Nuevo producto";
  $("btn-guardar-producto").textContent = "Crear producto";
  $("btn-cancelar-edicion").hidden = true; $("p-editar").value = "";
}
$("p-editar").addEventListener("change", async (e) => {
  if (!e.target.value) { limpiarFormulario(); return; }
  const p = await intentar(() => api("GET", "/productos/" + e.target.value)); if (!p) return;
  editando = p;
  $("p-sku").value = p.sku; $("p-sku").disabled = true; $("p-nombre").value = p.nombre;
  $("p-categoria").value = p.categoria; $("p-precio").value = p.precio; $("p-stock").value = p.stock;
  $("p-descripcion").value = p.descripcion; $("p-etiquetas").value = p.etiquetas.join(", ");
  $("p-atributos").value = JSON.stringify(p.atributos);
  $("titulo-producto").textContent = "Editar " + p.sku + " (versión " + p.version + ")";
  $("btn-guardar-producto").textContent = "Guardar cambios";
  $("btn-cancelar-edicion").hidden = false;
});
$("btn-cancelar-edicion").addEventListener("click", limpiarFormulario);
$("form-producto").addEventListener("submit", async (e) => {
  e.preventDefault();
  let atributos = {};
  const txt = $("p-atributos").value.trim();
  if (txt) { try { atributos = JSON.parse(txt); } catch { aviso("Los atributos no son un JSON válido.", "error"); return; } }
  const cuerpo = {
    nombre: $("p-nombre").value, categoria: $("p-categoria").value, precio: Number($("p-precio").value),
    stock: Number($("p-stock").value), descripcion: $("p-descripcion").value, atributos,
    etiquetas: $("p-etiquetas").value.split(",").map((x) => x.trim()).filter(Boolean),
  };
  const r = editando
    ? await intentar(() => api("PATCH", "/productos/" + editando.sku, { ...cuerpo, version: editando.version }), "Producto actualizado")
    : await intentar(() => api("POST", "/productos", { ...cuerpo, sku: $("p-sku").value }), "Producto creado");
  if (r) { limpiarFormulario(); cargarAdmin(); }
  else if (editando) { /* conflicto: se recarga la ficha para que vea la version nueva */ }
});
$("form-cliente").addEventListener("submit", async (e) => {
  e.preventDefault();
  const r = await intentar(() => api("POST", "/clientes", { nombre: $("c-nombre").value,
    correo: $("c-correo").value, telefono: $("c-telefono").value }), "Cliente creado");
  if (r) { $("form-cliente").reset(); await cargarClientes(); }
});

/* ---------- Reportes ---------- */
async function cargarReportes() {
  const r = await intentar(() => api("GET", "/reportes")); if (!r) return;
  const a = await intentar(() => api("GET", "/auditoria")) || [];
  vaciar($("rep-categoria")); vaciar($("rep-top")); vaciar($("rep-auditoria"));
  $("rep-categoria").append(tabla([{ titulo: "Categoría", celda: (x) => x.categoria },
    { titulo: "Unidades", num: true, celda: (x) => x.unidades }, { titulo: "Ingresos", num: true, celda: (x) => dinero(x.ingresos) }],
    r.ventas_por_categoria, "Aún no hay ventas."));
  $("rep-top").append(tabla([{ titulo: "Producto", celda: (x) => x.nombre }, { titulo: "Unidades", num: true, celda: (x) => x.unidades },
    { titulo: "Ingresos", num: true, celda: (x) => dinero(x.ingresos) }], r.top_productos, "Aún no hay ventas."));
  $("rep-auditoria").append(tabla([{ titulo: "Fecha", celda: (x) => fecha(x.fecha) }, { titulo: "SKU", celda: (x) => x.sku },
    { titulo: "Cambio", num: true, celda: (x) => (x.cambio > 0 ? "+" : "") + x.cambio }, { titulo: "Motivo", celda: (x) => x.motivo },
    { titulo: "Pedido", celda: (x) => x.id_pedido ?? "" }, { titulo: "Usuario BD", celda: (x) => x.usuario_bd }], a));
}

/* ---------- Concurrencia ---------- */
$("btn-demo").addEventListener("click", async () => {
  const caja = $("demo-resultado"); vaciar(caja);
  const r = await intentar(() => api("POST", "/demo/concurrencia",
    { modo: $("d-modo").value, compradores: Number($("d-compradores").value) })); if (!r) return;
  caja.append(h("div", { class: "resultado-demo" },
    h("div", { class: "dato" }, h("b", {}, r.stock_inicial), "Stock inicial"),
    h("div", { class: "dato" }, h("b", {}, r.compradores), "Compradores a la vez"),
    h("div", { class: "dato" }, h("b", {}, r.vendidos), "Ventas realizadas"),
    h("div", { class: "dato" }, h("b", {}, r.rechazados), "Rechazados"),
    h("div", { class: "dato" }, h("b", {}, r.stock_final), "Stock final"),
    h("div", { class: "veredicto " + (r.sobreventa ? "mal" : "bien") },
      r.sobreventa
        ? `SOBREVENTA: se vendieron ${r.vendidos} piezas con solo ${r.stock_inicial} en existencia. Todos leyeron el stock antes de que alguien lo descontara (actualización perdida).`
        : `CORRECTO: se vendió ${r.vendidos} pieza y los demás fueron rechazados. El bloqueo de fila obligó a esperar su turno. (${r.milisegundos} ms)`)));
});

/* ---------- Arranque ---------- */
(async function iniciar() {
  await cargarSalud();
  try { await cargarClientes(); await cargarFiltros(); } catch (e) { aviso(e.message, "error"); }
  cargarCatalogo(); contarCarrito();
  setInterval(cargarSalud, 20000);
})();
