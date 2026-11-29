-- =====================================================================
-- 03_datos_ejemplo.sql  ·  Datos ficticios para pruebas y demostracion
--   psql -h <host> -U postgres -d tienda_bda -f sql/03_datos_ejemplo.sql
-- =====================================================================
\encoding UTF8
SET search_path = tienda;

INSERT INTO categorias (nombre) VALUES
  ('Electrónica'), ('Hogar'), ('Libros'), ('Deportes')
ON CONFLICT (nombre) DO NOTHING;

INSERT INTO clientes (nombre, correo, telefono) VALUES
  ('Ana López',    'ana.lopez@ejemplo.com',    '9991110001'),
  ('Carlos Pérez', 'carlos.perez@ejemplo.com', '9991110002'),
  ('Sofía Ramírez','sofia.ramirez@ejemplo.com','9991110003'),
  ('Luis Mendoza', 'luis.mendoza@ejemplo.com', '9991110004')
ON CONFLICT (correo) DO NOTHING;

INSERT INTO productos (sku, nombre, id_categoria, precio, stock)
SELECT v.sku, v.nombre, c.id_categoria, v.precio, v.stock
FROM (VALUES
  ('ELE-001','Audífonos inalámbricos',      'Electrónica', 899.00, 25),
  ('ELE-002','Teclado mecánico',            'Electrónica',1299.00, 12),
  ('ELE-003','Cargador USB-C 65W',          'Electrónica', 449.00, 40),
  ('HOG-001','Lámpara de escritorio LED',   'Hogar',       389.50, 18),
  ('HOG-002','Cafetera de goteo',           'Hogar',       759.00,  8),
  ('LIB-001','Bases de datos avanzadas',    'Libros',      520.00, 15),
  ('LIB-002','Python para ingeniería',      'Libros',      480.00, 20),
  ('DEP-001','Balón de fútbol no. 5',       'Deportes',    350.00, 30),
  ('DEP-002','Tapete de yoga',              'Deportes',    299.00,  3)
) AS v(sku, nombre, categoria, precio, stock)
JOIN categorias c ON c.nombre = v.categoria
ON CONFLICT (sku) DO NOTHING;
