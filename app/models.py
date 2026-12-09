from sqlalchemy import Column, Integer, String, Float, ForeignKey, DateTime
from sqlalchemy.orm import relationship, declarative_base
from datetime import datetime

Base = declarative_base()

#One to-many relationship between Supplier and Product
class Supplier(Base):
    __tablename__ = "suppliers"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    edrpou = Column(String, unique=True)
    phone = Column(String)
    products = relationship("Product", back_populates="supplier")

///One to-one relationship between StorageCell and Product
class StorageCell(Base):
    """Cell topology of the racking system AS/RS"""
    __tablename__ = "storage_cells"
    id = Column(Integer, primary_key=True, index=True)
    coord_x = Column(Integer, nullable=False)
    coord_y = Column(Integer, nullable=False)
    rfid_reader_id = Column(String)
    status = Column(String, default="FREE")
    product = relationship("Product", back_populates="cell", uselist=False)

# Many-to-one relationship between Product and Supplier, and one-to-many relationship between Product and StockMovement
class Product(Base):
    __tablename__ = "products"
    id = Column(Integer, primary_key=True, index=True)
    sku = Column(String, unique=True, index=True, nullable=False)
    name = Column(String, nullable=False)
    quantity = Column(Integer, default=0)
    min_stock = Column(Integer, default=5)
    price = Column(Float, nullable=False)
    supplier_id = Column(Integer, ForeignKey("suppliers.id"))
    cell_id = Column(Integer, ForeignKey("storage_cells.id"), nullable=True)

    supplier = relationship("Supplier", back_populates="products")
    cell = relationship("StorageCell", back_populates="product")
    movements = relationship("StockMovement", back_populates="product")

# Many-to-one relationship between StockMovement and Product
class StockMovement(Base):
    __tablename__ = "stock_movements"
    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(Integer, ForeignKey("products.id"))
    movement_type = Column(String)
    quantity = Column(Integer)
    document_number = Column(String)
    document_type = Column(String)
    total_cost = Column(Float)
    timestamp = Column(DateTime, default=datetime.utcnow)

    product = relationship("Product", back_populates="movements")