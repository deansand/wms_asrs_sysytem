from abc import ABC, abstractmethod
from datetime import datetime
from typing import List
import uuid

# 1. GoF PATTERN: SINGLETON
class WarehouseConfig:
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(WarehouseConfig, cls).__new__(cls)
            cls._instance.warehouse_name = "Автоматизований склад AS/RS №1"
            cls._instance.grid_rows = 4
            cls._instance.grid_cols = 6
            cls._instance.alerts_log = []
        return cls._instance

# 2. GoF PATTERN: OBSERVER
class StockObserver(ABC):
    @abstractmethod
    def update(self, product) -> None:
        pass

class LowStockAlertObserver(StockObserver):
    def update(self, product) -> None:
        if product.quantity <= product.min_stock:
            config = WarehouseConfig()
            msg = (
                f"[МІНІМАЛЬНИЙ ЗАПАС] Товар '{product.name}' (Арт. {product.sku}): "
                f"залишок {product.quantity} шт. (мін. норма: {product.min_stock} шт.)"
            )
            config.alerts_log.insert(0, {"time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "message": msg})

class ASRSControllerObserver(StockObserver):
    def update(self, product) -> None:
        if product.cell:
            status = "OCCUPIED" if product.quantity > 0 else "FREE"
            print(f"[AS/RS SYNC] Комірка ({product.cell.coord_x}, {product.cell.coord_y}) -> {status}")

# 3. GoF PATTERN: FACTORY METHOD
class WarehouseDocument:
    def __init__(self, doc_type: str, doc_number: str, product_name: str, sku: str, qty: int, total_sum: float):
        self.doc_type = doc_type
        self.doc_number = doc_number
        self.product_name = product_name
        self.sku = sku
        self.qty = qty
        self.total_sum = total_sum
        self.created_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def to_dict(self):
        return self.__dict__

class DocumentCreator(ABC):
    @abstractmethod
    def create_document(self, product, qty: int) -> WarehouseDocument:
        pass

class ReceiptInvoiceCreator(DocumentCreator):
    def create_document(self, product, qty: int) -> WarehouseDocument:
        num = f"ПН-{uuid.uuid4().hex[:6].upper()}"
        return WarehouseDocument("Прибуткова накладна", num, product.name, product.sku, qty, qty * product.price)

class ShipmentInvoiceCreator(DocumentCreator):
    def create_document(self, product, qty: int) -> WarehouseDocument:
        num = f"ВН-{uuid.uuid4().hex[:6].upper()}"
        return WarehouseDocument("Видаткова накладна", num, product.name, product.sku, qty, qty * product.price)

class WriteOffActCreator(DocumentCreator):
    def create_document(self, product, qty: int) -> WarehouseDocument:
        num = f"АС-{uuid.uuid4().hex[:6].upper()}"
        return WarehouseDocument("Акт списання", num, product.name, product.sku, qty, qty * product.price)

# 4. GoF PATTERN: STRATEGY
class ValuationStrategy(ABC):
    @abstractmethod
    def evaluate(self, products: list) -> float:
        pass

class CurrentPriceValuation(ValuationStrategy):
    def evaluate(self, products: list) -> float:
        return round(sum(p.quantity * p.price for p in products), 2)

class WholesaleDiscountValuation(ValuationStrategy):
    def evaluate(self, products: list) -> float:
        return round(sum(p.quantity * p.price * 0.85 for p in products), 2)

# 5. GoF PATTERN: FACADE
class WarehouseFacade:
    def __init__(self, db_session):
        self.db = db_session
        self.observers: List[StockObserver] = [LowStockAlertObserver(), ASRSControllerObserver()]
        self.valuation_strategy: ValuationStrategy = CurrentPriceValuation()

    def set_valuation_strategy(self, strategy: ValuationStrategy):
        self.valuation_strategy = strategy

    def _notify(self, product):
        for observer in self.observers:
            observer.update(product)

    def process_movement(self, product, movement_type: str, quantity: int):
        from app.models import StockMovement

        if quantity <= 0:
            raise ValueError("Кількість товару в операції має бути більшою за 0!")

        if movement_type == "IN":
            product.quantity += quantity
            creator = ReceiptInvoiceCreator()
        elif movement_type == "OUT":
            if product.quantity < quantity:
                raise ValueError("Недостатньо товару на складі для відвантаження!")
            product.quantity -= quantity
            creator = ShipmentInvoiceCreator()
        elif movement_type == "WRITEOFF":
            if product.quantity < quantity:
                raise ValueError("Недостатньо товару на складі для списання!")
            product.quantity -= quantity
            creator = WriteOffActCreator()
        else:
            raise ValueError("Невідомий тип операції")

        if product.cell:
            product.cell.status = "OCCUPIED" if product.quantity > 0 else "FREE"

        doc = creator.create_document(product, quantity)
        movement = StockMovement(
            product_id=product.id,
            movement_type=movement_type,
            quantity=quantity,
            document_number=doc.doc_number,
            document_type=doc.doc_type,
            total_cost=doc.total_sum
        )
        self.db.add(movement)
        self.db.commit()
        self.db.refresh(product)

        self._notify(product)
        return doc.to_dict()