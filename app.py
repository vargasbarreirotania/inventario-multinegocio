# -*- coding: utf-8 -*-
"""
Created on Mon Dec 14 14:37:34 2026

@author: TaniaVargasBarreiro and Gemini
"""

import csv
import hashlib
import io
import json
import sqlite3
import os
from datetime import datetime
from typing import Dict, Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from pathlib import Path
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.responses import JSONResponse

DB_PATH = os.getenv("DB_PATH", str(Path(__file__).with_name("inventario_multinegocio.db")))

app = FastAPI(title="Sistema de Inventario Móvil Multi-Negocio")

@app.get("/")
def home():
    return FileResponse(Path(__file__).with_name("index.html"))

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/api/{negocio_id}/respaldo.json")
def respaldo_json(negocio_id: str):
    conn = get_conn()
    productos = [dict(r) for r in conn.execute(
        "SELECT * FROM productos WHERE negocio_id = ? ORDER BY id", (negocio_id,)
    ).fetchall()]
    transacciones = []
    for r in conn.execute(
        "SELECT * FROM transacciones WHERE negocio_id = ? ORDER BY id DESC", (negocio_id,)
    ).fetchall():
        item = dict(r)
        item["productos"] = json.loads(item.pop("productos_json"))
        transacciones.append(item)
    conn.close()
    payload = {
        "negocio_id": negocio_id,
        "generado_en": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "productos": productos,
        "transacciones": transacciones,
    }
    return JSONResponse(
        content=payload,
        headers={"Content-Disposition": f'attachment; filename="respaldo_{negocio_id}.json"'},
    )

@app.get("/api/{negocio_id}/productos.csv")
def productos_csv(negocio_id: str):
    conn = get_conn()
    rows = conn.execute(
        "SELECT id, nombre, precio, stock, descripcion FROM productos WHERE negocio_id = ? ORDER BY nombre",
        (negocio_id,),
    ).fetchall()
    conn.close()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["id", "nombre", "precio", "stock", "descripcion"])
    for r in rows:
        writer.writerow([r["id"], r["nombre"], r["precio"], r["stock"], r["descripcion"]])

    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="productos_{negocio_id}.csv"'},
    )

def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()

db_parent = Path(DB_PATH).parent
if str(db_parent) not in ("", "."):
    db_parent.mkdir(parents=True, exist_ok=True)

def init_db():
    conn = get_conn()
    cur = conn.cursor()

    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS negocios (
            id TEXT PRIMARY KEY,
            nombre TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS usuarios (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            negocio_id TEXT NOT NULL,
            username TEXT NOT NULL,
            email TEXT,
            rol TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            UNIQUE(negocio_id, username)
        );

        CREATE TABLE IF NOT EXISTS productos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            negocio_id TEXT NOT NULL,
            nombre TEXT NOT NULL,
            precio REAL NOT NULL,
            stock INTEGER NOT NULL,
            descripcion TEXT DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS clientes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            negocio_id TEXT NOT NULL,
            nombre TEXT NOT NULL,
            apellido TEXT DEFAULT '',
            telefono TEXT DEFAULT '',
            email TEXT DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS proveedores (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            negocio_id TEXT NOT NULL,
            nombre_empresa TEXT NOT NULL,
            contacto TEXT DEFAULT '',
            telefono TEXT DEFAULT '',
            email TEXT DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS transacciones (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            negocio_id TEXT NOT NULL,
            tipo TEXT NOT NULL,
            fecha TEXT NOT NULL,
            id_referencia INTEGER,
            nombre_referencia TEXT,
            total REAL NOT NULL,
            observaciones TEXT DEFAULT '',
            productos_json TEXT NOT NULL
        );
        """
    )

# Semillas iniciales para probar Vivero y Droguería por separado
    cur.execute("INSERT OR IGNORE INTO negocios (id, nombre) VALUES ('vivero', 'Vivero Jardin Del Alma')")
    cur.execute("INSERT OR IGNORE INTO negocios (id, nombre) VALUES ('drogueria', 'Droguería Familiar')")

    usuarios_iniciales = [
        ("vivero", "0510"),
        ("drogueria", "1212"),
    ]

    for neg, clave in usuarios_iniciales:
        cur.execute(
            """
            INSERT OR IGNORE INTO usuarios (negocio_id, username, email, rol, password_hash)
            VALUES (?, 'admin', ?, 'Administrador', ?)
            """,
            (neg, f"admin@{neg}.com", hash_password(clave)),
        )

    # Productos de ejemplo si está vacío
    cur.execute("SELECT COUNT(*) as c FROM productos")
    if cur.fetchone()["c"] == 0:
        cur.executemany(
            "INSERT INTO productos (negocio_id, nombre, precio, stock, descripcion) VALUES (?, ?, ?, ?, ?)",
            [
                ("vivero", "Orquídea Phalaenopsis", 45000, 12, "Incluye matera plástica #14 y sustrato corteza"),
                ("vivero", "Tierra Abonada 5kg", 12000, 30, "Sustrato orgánico listo para siembra"),
                ("drogueria", "Acetaminofén 500mg", 3500, 80, "Caja x 10 tabletas - Genérico"),
                ("drogueria", "Jarabe Tos Infantil", 18500, 25, "Frasco x 120 ml"),
            ],
        )

    conn.commit()
    conn.close()


@app.on_event("startup")
def startup():
    init_db()


# --- MODELOS ---
class LoginRequest(BaseModel):
    negocio_id: str
    username: str
    password: str


class ProductoIn(BaseModel):
    nombre: str
    precio: float
    stock: int
    descripcion: str = ""


class ClienteIn(BaseModel):
    nombre: str
    apellido: str = ""
    telefono: str = ""
    email: str = ""


class ProveedorIn(BaseModel):
    nombre_empresa: str
    contacto: str = ""
    telefono: str = ""
    email: str = ""


class ItemTransaccion(BaseModel):
    producto_id: int
    cantidad: int
    precio_unitario: float


class TransaccionIn(BaseModel):
    id_referencia: Optional[int] = None
    nombre_referencia: str = "Mostrador"
    observaciones: str = ""
    items: list[ItemTransaccion]


# --- ENDPOINTS ---
@app.post("/api/login")
def login(data: LoginRequest):
    conn = get_conn()
    user = conn.execute(
        "SELECT * FROM usuarios WHERE negocio_id = ? AND LOWER(username) = LOWER(?)",
        (data.negocio_id.strip().lower(), data.username.strip()),
    ).fetchone()
    conn.close()

    if not user or user["password_hash"] != hash_password(data.password):
        raise HTTPException(status_code=401, detail="Negocio, usuario o contraseña incorrectos")

    return {
        "id": user["id"],
        "negocio_id": user["negocio_id"],
        "username": user["username"],
        "rol": user["rol"],
    }


@app.get("/api/{negocio_id}/productos")
def listar_productos(negocio_id: str, q: str = ""):
    conn = get_conn()
    like = f"%{q.strip().lower()}%"
    rows = conn.execute(
        """
        SELECT * FROM productos
        WHERE negocio_id = ? AND (LOWER(nombre) LIKE ? OR LOWER(descripcion) LIKE ? OR CAST(id AS TEXT) LIKE ?)
        ORDER BY nombre
        """,
        (negocio_id, like, like, like),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.post("/api/{negocio_id}/productos")
def crear_producto(negocio_id: str, prod: ProductoIn):
    if prod.precio < 0 or prod.stock < 0:
        raise HTTPException(status_code=400, detail="Precio y stock deben ser positivos")
    conn = get_conn()
    cur = conn.execute(
        "INSERT INTO productos (negocio_id, nombre, precio, stock, descripcion) VALUES (?, ?, ?, ?, ?)",
        (negocio_id, prod.nombre.strip(), prod.precio, prod.stock, prod.descripcion.strip()),
    )
    conn.commit()
    nuevo_id = cur.lastrowid
    conn.close()
    return {"id": nuevo_id, **prod.model_dump()}


@app.put("/api/{negocio_id}/productos/{producto_id}")
def editar_producto(negocio_id: str, producto_id: int, prod: ProductoIn):
    conn = get_conn()
    cur = conn.execute(
        """
        UPDATE productos SET nombre = ?, precio = ?, stock = ?, descripcion = ?
        WHERE negocio_id = ? AND id = ?
        """,
        (prod.nombre.strip(), prod.precio, prod.stock, prod.descripcion.strip(), negocio_id, producto_id),
    )
    conn.commit()
    conn.close()
    if cur.rowcount == 0:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    return {"ok": True}


@app.delete("/api/{negocio_id}/productos/{producto_id}")
def eliminar_producto(negocio_id: str, producto_id: int):
    conn = get_conn()
    cur = conn.execute("DELETE FROM productos WHERE negocio_id = ? AND id = ?", (negocio_id, producto_id))
    conn.commit()
    conn.close()
    if cur.rowcount == 0:
        raise HTTPException(status_code=404, detail="Producto no encontrado")
    return {"ok": True}


@app.post("/api/{negocio_id}/ventas")
def registrar_venta(negocio_id: str, venta: TransaccionIn):
    if not venta.items:
        raise HTTPException(status_code=400, detail="El carrito está vacío")

    conn = get_conn()
    try:
        total = 0.0
        detalle: Dict[str, dict] = {}

        for item in venta.items:
            prod = conn.execute(
                "SELECT * FROM productos WHERE negocio_id = ? AND id = ?",
                (negocio_id, item.producto_id),
            ).fetchone()
            if not prod:
                raise HTTPException(status_code=404, detail=f"Producto {item.producto_id} no existe")
            if item.cantidad <= 0 or prod["stock"] < item.cantidad:
                raise HTTPException(
                    status_code=400,
                    detail=f"Stock insuficiente para {prod['nombre']} (disponible: {prod['stock']})",
                )

            subtotal = item.cantidad * item.precio_unitario
            total += subtotal
            conn.execute(
                "UPDATE productos SET stock = stock - ? WHERE negocio_id = ? AND id = ?",
                (item.cantidad, negocio_id, item.producto_id),
            )
            detalle[str(item.producto_id)] = {
                "nombre": prod["nombre"],
                "cantidad": item.cantidad,
                "precio_venta": item.precio_unitario,
                "subtotal": subtotal,
            }

        fecha = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conn.execute(
            """
            INSERT INTO transacciones (negocio_id, tipo, fecha, id_referencia, nombre_referencia, total, observaciones, productos_json)
            VALUES (?, 'VENTA', ?, ?, ?, ?, ?, ?)
            """,
            (
                negocio_id,
                fecha,
                venta.id_referencia,
                venta.nombre_referencia.strip() or "Mostrador",
                total,
                venta.observaciones.strip(),
                json.dumps(detalle, ensure_ascii=False),
            ),
        )
        conn.commit()
        return {"ok": True, "total": total, "fecha": fecha}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@app.post("/api/{negocio_id}/compras")
def registrar_compra(negocio_id: str, compra: TransaccionIn):
    if not compra.items:
        raise HTTPException(status_code=400, detail="El carrito de compra está vacío")

    conn = get_conn()
    try:
        total = 0.0
        detalle: Dict[str, dict] = {}

        for item in compra.items:
            prod = conn.execute(
                "SELECT * FROM productos WHERE negocio_id = ? AND id = ?",
                (negocio_id, item.producto_id),
            ).fetchone()
            if not prod:
                raise HTTPException(status_code=404, detail=f"Producto {item.producto_id} no existe")
            if item.cantidad <= 0 or item.precio_unitario <= 0:
                raise HTTPException(status_code=400, detail="Cantidad y costo deben ser positivos")

            subtotal = item.cantidad * item.precio_unitario
            total += subtotal
            conn.execute(
                "UPDATE productos SET stock = stock + ? WHERE negocio_id = ? AND id = ?",
                (item.cantidad, negocio_id, item.producto_id),
            )
            detalle[str(item.producto_id)] = {
                "nombre": prod["nombre"],
                "cantidad": item.cantidad,
                "costo_compra": item.precio_unitario,
                "subtotal": subtotal,
            }

        fecha = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conn.execute(
            """
            INSERT INTO transacciones (negocio_id, tipo, fecha, id_referencia, nombre_referencia, total, observaciones, productos_json)
            VALUES (?, 'COMPRA', ?, ?, ?, ?, ?, ?)
            """,
            (
                negocio_id,
                fecha,
                compra.id_referencia,
                compra.nombre_referencia.strip() or "Proveedor General",
                total,
                compra.observaciones.strip(),
                json.dumps(detalle, ensure_ascii=False),
            ),
        )
        conn.commit()
        return {"ok": True, "total": total, "fecha": fecha}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@app.get("/api/{negocio_id}/historial")
def listar_historial(negocio_id: str):
    conn = get_conn()
    rows = conn.execute(
        "SELECT * FROM transacciones WHERE negocio_id = ? ORDER BY id DESC",
        (negocio_id,),
    ).fetchall()
    conn.close()
    salida = []
    for r in rows:
        item = dict(r)
        item["productos"] = json.loads(item.pop("productos_json"))
        salida.append(item)
    return salida


@app.get("/api/{negocio_id}/reportes")
def obtener_reportes(negocio_id: str):
    conn = get_conn()
    rows = conn.execute(
        "SELECT total, productos_json FROM transacciones WHERE negocio_id = ? AND tipo = 'VENTA'",
        (negocio_id,),
    ).fetchall()
    conn.close()

    total_ingresos = 0.0
    conteo: Dict[str, int] = {}
    for r in rows:
        total_ingresos += r["total"]
        prods = json.loads(r["productos_json"])
        for p in prods.values():
            conteo[p["nombre"]] = conteo.get(p["nombre"], 0) + p["cantidad"]

    top_5 = sorted(conteo.items(), key=lambda x: x[1], reverse=True)[:5]
    return {
        "total_ventas": len(rows),
        "total_ingresos": total_ingresos,
        "top_5": [{"nombre": n, "cantidad": c} for n, c in top_5],
    }
