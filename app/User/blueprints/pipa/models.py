from datetime import date, datetime
from sqlalchemy import event
from app.extensions import db


PIPA_TARIFFS_MXN = {
    "Doméstico": {5000: 450.00, 10000: 800.00, 20000: 1450.00},
    "Comercial": {5000: 650.00, 10000: 1150.00, 20000: 2100.00},
    "Industrial": {5000: 850.00, 10000: 1550.00, 20000: 2800.00},
    "Emergencia": {5000: 400.00, 10000: 700.00, 20000: 1300.00},
}

PIPA_CAPACITIES = (5000, 10000, 20000)
PIPA_SERVICE_TYPES = ("Doméstico", "Comercial", "Industrial", "Emergencia")
PIPA_STATUSES = ("Pendiente", "Aprobada", "En Camino", "Entregada", "Cancelada")


def calculate_pipa_cost(capacity_liters: int, service_type: str) -> float:
    """Calcula la tarifa estimada en MXN según capacidad y tipo de servicio."""
    by_type = PIPA_TARIFFS_MXN.get(service_type, PIPA_TARIFFS_MXN["Doméstico"])
    if capacity_liters in by_type:
        return float(by_type[capacity_liters])
    return round((int(capacity_liters) / 1000.0) * 90.0, 2)


class PipaRequest(db.Model):
    __tablename__ = "pipa_requests"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    folio = db.Column(db.String(32), unique=True, nullable=False, index=True)

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    service_area_id = db.Column(
        db.Integer,
        db.ForeignKey("service_areas.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    storage_tank_id = db.Column(
        db.Integer,
        db.ForeignKey("storage_tank.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    requester_name = db.Column(db.String(120), nullable=False)
    phone = db.Column(db.String(32), nullable=False)
    address = db.Column(db.String(255), nullable=False)
    capacity_liters = db.Column(db.Integer, nullable=False, default=10000)
    service_type = db.Column(db.String(40), nullable=False, default="Doméstico")
    preferred_date = db.Column(db.Date, nullable=False, default=date.today)

    estimated_cost = db.Column(db.Numeric(10, 2), nullable=False, default=800.00)
    payment_status = db.Column(db.String(20), nullable=False, default="Pendiente")
    payment_method = db.Column(db.String(32), nullable=True)

    status = db.Column(db.String(24), nullable=False, default="Pendiente")
    assigned_unit = db.Column(db.String(80), nullable=True)
    driver_name = db.Column(db.String(100), nullable=True)
    remarks = db.Column(db.Text, nullable=True)
    staff_notes = db.Column(db.Text, nullable=True)

    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.now, onupdate=datetime.now)
    delivered_at = db.Column(db.DateTime, nullable=True)

    user = db.relationship("User", backref=db.backref("pipa_requests", lazy="dynamic"))
    service_area = db.relationship("ServiceArea", backref=db.backref("pipa_requests", lazy="dynamic"), lazy="joined")
    storage_tank = db.relationship("StorageTank", backref=db.backref("pipa_requests", lazy="dynamic"), lazy="joined")

    def __repr__(self):
        return f"<PipaRequest {self.folio} ({self.status})>"


@event.listens_for(PipaRequest, "before_insert")
def _generate_pipa_folio(mapper, connection, target):
    if target.folio:
        return
    last_id = connection.execute(db.select(db.func.max(PipaRequest.id))).scalar()
    next_num = (last_id or 0) + 1
    target.folio = f"PIPA-{date.today().year}-{next_num:04d}"
