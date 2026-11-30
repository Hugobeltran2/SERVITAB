"""
Script para limpiar datos de prueba y conservar solo la infraestructura operativa.
Elimina: receipts, invoices, meter_readings, meters, customers, treatment_records
Conserva: users, water_sources, chemical, storage_tank, service_areas, pipelines
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app import create_app
from app.extensions import db

app = create_app()

with app.app_context():
    from app.Admin.blueprints.receipt.models import Receipt
    from app.Admin.blueprints.invoice.models import Invoice
    from app.Admin.blueprints.meter_reading.models import MeterReading
    from app.Admin.blueprints.meter.models import Meter
    from app.Admin.blueprints.customer.models import Customer
    from app.Admin.blueprints.treatment_record.models import TreatmentRecord

    # Orden de eliminación respetando FK
    counts = {}
    for model, name in [
        (Receipt, "receipts"),
        (Invoice, "invoices"),
        (MeterReading, "meter_readings"),
        (Meter, "meters"),
        (Customer, "customers"),
        (TreatmentRecord, "treatment_records"),
    ]:
        n = model.query.count()
        if n > 0:
            model.query.delete()
        counts[name] = n

    db.session.commit()

    print("=== Limpieza de datos de prueba completada ===")
    for name, n in counts.items():
        print(f"  {name}: {n} registros eliminados")

    # Verificar lo que queda
    from app.Auth.blueprints.auth.models import User
    from app.Admin.blueprints.source.models import WaterSource
    from app.Admin.blueprints.chemical.models import Chemical
    from app.Admin.blueprints.storage_tank.models import StorageTank
    from app.Admin.blueprints.service_area.models import ServiceArea
    from app.Admin.blueprints.pipeline.models import Pipeline

    print("\n=== Datos conservados (infraestructura) ===")
    for model, name in [
        (User, "users"),
        (WaterSource, "water_sources"),
        (Chemical, "chemicals"),
        (StorageTank, "storage_tanks"),
        (ServiceArea, "service_areas"),
        (Pipeline, "pipelines"),
    ]:
        print(f"  {name}: {model.query.count()} registros")

    print("\n¡Base de datos limpia y lista para producción!")
