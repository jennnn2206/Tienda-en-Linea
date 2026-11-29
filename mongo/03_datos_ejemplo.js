// =====================================================================
// 03_datos_ejemplo.js · Catalogo de ejemplo (generado de catalogo_ejemplo.json)
//   mongosh "<MONGO_URI_ADMIN>" mongo/03_datos_ejemplo.js
// Es idempotente: usa upsert por sku y conserva el resumen de resenas.
// =====================================================================
const bd = db.getSiblingDB('tienda_bda');
const docs = [
  {
    "sku": "ELE-001",
    "nombre": "Audífonos inalámbricos",
    "descripcion": "Audífonos Bluetooth 5.3 con cancelación de ruido y estuche de carga.",
    "categoria": "Electrónica",
    "etiquetas": [
      "audio",
      "bluetooth",
      "inalámbrico"
    ],
    "atributos": {
      "marca": "SonoMax",
      "autonomia_horas": 30,
      "color": "negro",
      "bluetooth": "5.3"
    }
  },
  {
    "sku": "ELE-002",
    "nombre": "Teclado mecánico",
    "descripcion": "Teclado mecánico retroiluminado con switches rojos y distribución en español.",
    "categoria": "Electrónica",
    "etiquetas": [
      "periférico",
      "gaming",
      "oficina"
    ],
    "atributos": {
      "marca": "KeyForge",
      "switches": "rojo",
      "retroiluminado": true,
      "layout": "ES"
    }
  },
  {
    "sku": "ELE-003",
    "nombre": "Cargador USB-C 65W",
    "descripcion": "Cargador compacto de 65 W con tecnología GaN para laptop y teléfono.",
    "categoria": "Electrónica",
    "etiquetas": [
      "carga",
      "usb-c",
      "laptop"
    ],
    "atributos": {
      "marca": "VoltGo",
      "potencia_w": 65,
      "puertos": 2
    }
  },
  {
    "sku": "HOG-001",
    "nombre": "Lámpara de escritorio LED",
    "descripcion": "Lámpara con tres temperaturas de color y brillo regulable.",
    "categoria": "Hogar",
    "etiquetas": [
      "iluminación",
      "oficina"
    ],
    "atributos": {
      "material": "aluminio",
      "temperaturas_k": [
        2700,
        4000,
        6500
      ],
      "potencia_w": 9
    }
  },
  {
    "sku": "HOG-002",
    "nombre": "Cafetera de goteo",
    "descripcion": "Cafetera de 12 tazas con jarra de vidrio y plato calefactor.",
    "categoria": "Hogar",
    "etiquetas": [
      "cocina",
      "café"
    ],
    "atributos": {
      "capacidad_tazas": 12,
      "programable": true,
      "material_jarra": "vidrio"
    }
  },
  {
    "sku": "LIB-001",
    "nombre": "Bases de datos avanzadas",
    "descripcion": "Texto sobre modelos relacionales y no relacionales, transacciones y concurrencia.",
    "categoria": "Libros",
    "etiquetas": [
      "universidad",
      "bases de datos"
    ],
    "atributos": {
      "autor": "Equipo académico",
      "paginas": 420,
      "idioma": "es",
      "isbn": "000-0-00-000000-0"
    }
  },
  {
    "sku": "LIB-002",
    "nombre": "Python para ingeniería",
    "descripcion": "Introducción a Python con ejemplos de cálculo, datos y automatización.",
    "categoria": "Libros",
    "etiquetas": [
      "universidad",
      "programación",
      "python"
    ],
    "atributos": {
      "autor": "Equipo académico",
      "paginas": 360,
      "idioma": "es"
    }
  },
  {
    "sku": "DEP-001",
    "nombre": "Balón de fútbol no. 5",
    "descripcion": "Balón de entrenamiento número 5, cosido a máquina.",
    "categoria": "Deportes",
    "etiquetas": [
      "fútbol",
      "exterior"
    ],
    "atributos": {
      "talla": 5,
      "material": "PU",
      "peso_g": 430
    }
  },
  {
    "sku": "DEP-002",
    "nombre": "Tapete de yoga",
    "descripcion": "Tapete antiderrapante de 6 mm con correa de transporte.",
    "categoria": "Deportes",
    "etiquetas": [
      "yoga",
      "interior"
    ],
    "atributos": {
      "grosor_mm": 6,
      "largo_cm": 183,
      "color": "morado"
    }
  }
];
docs.forEach(d => {
  bd.catalogo.updateOne({ sku: d.sku },
    { $set: d, $setOnInsert: { resumen: { total: NumberInt(0), suma: NumberInt(0) } } },
    { upsert: true });
});
print('Catalogo de ejemplo cargado: ' + bd.catalogo.countDocuments() + ' productos');
