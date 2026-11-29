"""Carga el catalogo de ejemplo en MongoDB y asegura los indices.
Alternativa en Python a mongo/01_*.js y mongo/03_*.js (mismos indices y datos).

    python3 -m scripts.seed_mongo            # usa MONGO_URI y MONGO_DB del .env
Requiere un usuario con permiso de escritura e indices (el usuario administrador).
"""
import json
from pathlib import Path

from pymongo import ASCENDING, DESCENDING, MongoClient

from app.config import cargar_configuracion

RUTA = Path(__file__).resolve().parents[1] / "mongo" / "catalogo_ejemplo.json"


def main():
    cfg = cargar_configuracion()
    db = MongoClient(cfg.mongo_uri, serverSelectionTimeoutMS=8000)[cfg.mongo_db]
    db.catalogo.create_index([("sku", ASCENDING)], unique=True, name="uq_sku")
    db.catalogo.create_index("categoria", name="ix_categoria")
    db.catalogo.create_index("etiquetas", name="ix_etiquetas")
    db.resenas.create_index([("sku", ASCENDING), ("id_cliente", ASCENDING)], unique=True, name="uq_sku_cliente")
    db.resenas.create_index([("sku", ASCENDING), ("fecha", DESCENDING)], name="ix_sku_fecha")
    db.carritos.create_index("id_cliente", unique=True, name="uq_cliente")
    db.carritos.create_index("actualizado", expireAfterSeconds=604800, name="ttl_carrito")
    datos = json.loads(RUTA.read_text(encoding="utf-8"))
    for d in datos:
        db.catalogo.update_one({"sku": d["sku"]}, {"$set": d, "$setOnInsert": {"resumen": {"total": 0, "suma": 0}}},
                               upsert=True)
    print(f"Catalogo cargado: {db.catalogo.count_documents({})} productos en {cfg.mongo_db}")


if __name__ == "__main__":
    main()
