from fastapi import FastAPI, Depends, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from pydantic import BaseModel
from typing import Optional
import os

from app.models import Base, Product, Supplier, StorageCell, StockMovement
from app.patterns import WarehouseFacade, WarehouseConfig, WholesaleDiscountValuation

DATABASE_URL = "sqlite:///./warehouse_asrs.db"
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base.metadata.create_all(bind=engine)

app = FastAPI(title="WMS + AS/RS Система складського обліку")

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

@app.on_event("startup")
def seed_data():
    db = SessionLocal()
    if db.query(StorageCell).count() == 0:
        for x in range(1, 5):
            for y in range(1, 7):
                db.add(StorageCell(coord_x=x, coord_y=y, rfid_reader_id=f"RFID-CELL-{x}-{y}", status="FREE"))
        sup = Supplier(name="ТОВ 'Електрон-Логістик'", edrpou="38492011", phone="+380671234567")
        db.add(sup)
        db.commit()
        cell1 = db.query(StorageCell).filter_by(coord_x=1, coord_y=1).first()
        cell1.status = "OCCUPIED"
        prod = Product(sku="RFID-88412", name="Кроковий двигун NEMA 17", quantity=12, min_stock=5, price=650.0, supplier_id=sup.id, cell_id=cell1.id)
        db.add(prod)
        db.commit()
    db.close()

class ProductCreate(BaseModel):
    sku: str
    name: str
    quantity: int
    min_stock: int
    price: float
    supplier_id: int
    cell_id: Optional[int] = None

class MovementCreate(BaseModel):
    sku: str
    movement_type: str
    quantity: int

class ASRSScanPayload(BaseModel):
    rfid_uid: str
    coord_x: int
    coord_y: int
    action: str = "IN"

@app.get("/api/products")
def get_products(db: Session = Depends(get_db)):
    products = db.query(Product).all()
    return [
        {
            "id": p.id, "sku": p.sku, "name": p.name, "quantity": p.quantity,
            "min_stock": p.min_stock, "price": p.price,
            "supplier": p.supplier.name if p.supplier else "-",
            "cell": f"({p.cell.coord_x}, {p.cell.coord_y})" if p.cell else "Не призначено",
            "low_stock": p.quantity <= p.min_stock
        }
        for p in products
    ]

@app.post("/api/products")
def create_product(item: ProductCreate, db: Session = Depends(get_db)):
    if db.query(Product).filter_by(sku=item.sku).first():
        raise HTTPException(status_code=400, detail="Товар із таким артикулом/RFID вже існує")
    prod = Product(**item.dict())
    if item.cell_id:
        cell = db.query(StorageCell).get(item.cell_id)
        if cell:
            cell.status = "OCCUPIED" if item.quantity > 0 else "FREE"
    db.add(prod)
    db.commit()
    return {"status": "created", "id": prod.id}

@app.post("/api/movements")
def register_movement(data: MovementCreate, db: Session = Depends(get_db)):
    clean_sku = data.sku.strip()
    product = db.query(Product).filter(Product.sku.ilike(clean_sku)).first()
    if not product:
        raise HTTPException(status_code=404, detail=f"Товар '{clean_sku}' не знайдено")
    facade = WarehouseFacade(db)
    try:
        doc = facade.process_movement(product, data.movement_type, data.quantity)
        return {"status": "success", "document": doc}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.post("/api/asrs/scan")
def asrs_hardware_webhook(payload: ASRSScanPayload, db: Session = Depends(get_db)):
    product = db.query(Product).filter_by(sku=payload.rfid_uid).first()
    cell = db.query(StorageCell).filter_by(coord_x=payload.coord_x, coord_y=payload.coord_y).first()
    if not product or not cell:
        raise HTTPException(status_code=404, detail="Невідома RFID-мітка або координати комірки")
    product.cell_id = cell.id
    facade = WarehouseFacade(db)
    doc = facade.process_movement(product, payload.action, 1)
    return {"status": "AS/RS synchronized", "cell": f"({cell.coord_x},{cell.coord_y})", "document": doc}

@app.get("/api/cells")
def get_cells(db: Session = Depends(get_db)):
    cells = db.query(StorageCell).all()
    return [
        {
            "id": c.id, "x": c.coord_x, "y": c.coord_y, "status": c.status,
            "product": c.product.name if c.product else None,
            "qty": c.product.quantity if c.product else 0
        }
        for c in cells
    ]

@app.get("/api/reports/summary")
def get_reports(valuation: str = "current", db: Session = Depends(get_db)):
    products = db.query(Product).all()
    movements = db.query(StockMovement).order_by(StockMovement.timestamp.desc()).limit(20).all()
    facade = WarehouseFacade(db)
    if valuation == "wholesale":
        facade.set_valuation_strategy(WholesaleDiscountValuation())
    total_value = facade.valuation_strategy.evaluate(products)

    return {
        "total_items": sum(p.quantity for p in products),
        "total_valuation": total_value,
        "valuation_method": valuation,
        "alerts": WarehouseConfig().alerts_log,
        "movements": [
            {
                "doc_num": m.document_number, "doc_type": m.document_type,
                "product": m.product.name if m.product else "-",
                "type": m.movement_type, "qty": m.quantity,
                "cost": m.total_cost, "time": m.timestamp.strftime("%Y-%m-%d %H:%M")
            }
            for m in movements
        ]
    }

@app.get("/api/suppliers")
def get_suppliers(db: Session = Depends(get_db)):
    return db.query(Supplier).all()

if os.path.exists("web"):
    app.mount("/web", StaticFiles(directory="web"), name="web")

@app.get("/")
def serve_ui():
    return FileResponse("web/index.html")