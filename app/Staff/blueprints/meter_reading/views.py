from datetime import datetime
from flask import Blueprint, render_template, request, redirect, url_for, flash

from app.extensions import db
from app.Auth.blueprints.auth.views import login_required, role_required
from app.Admin.blueprints.customer.models import Customer
from app.Admin.blueprints.meter.models import Meter
from app.Admin.blueprints.invoice.models import Invoice
from app.Admin.blueprints.invoice.views import sync_invoice_from_reading
from app.Admin.blueprints.meter_reading.models import MeterReading
from app.Admin.blueprints.receipt.models import Receipt
from app.Staff.helpers import current_staff_service_area_id, current_staff_user
from app.utils.billing import calculate_reading_values, customer_reading_snapshot, get_default_water_rate

meter_reading_bp = Blueprint("staff_meter_reading", __name__, template_folder="templates")


def _to_date(value):
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        return None


def _apply_filters(query, service_area_id):
    customer_id = request.args.get("customer_id", type=int)
    date_from = request.args.get("date_from")
    date_to = request.args.get("date_to")

    if service_area_id:
        query = query.join(Customer, Customer.id == MeterReading.customer_id).filter(
            Customer.service_area_id == service_area_id
        )

    if customer_id:
        query = query.filter(MeterReading.customer_id == customer_id)
    if date_from:
        d1 = _to_date(date_from)
        if d1:
            query = query.filter(MeterReading.reading_date >= d1)
    if date_to:
        d2 = _to_date(date_to)
        if d2:
            query = query.filter(MeterReading.reading_date <= d2)
    return query


def _customer_meter_map(service_area_id):
    query = Meter.query.join(Customer, Customer.id == Meter.customer_id)
    if service_area_id:
        query = query.filter(Customer.service_area_id == service_area_id)
    meters = query.order_by(Meter.id.asc()).all()

    customer_to_meter = {}
    for meter in meters:
        if meter.customer_id and meter.customer_id not in customer_to_meter:
            customer_to_meter[meter.customer_id] = {"id": meter.id, "serial": meter.meter_serial or ""}
    return customer_to_meter


def _allowed_customer(service_area_id, customer_id):
    if not customer_id:
        return None
    query = Customer.query.filter(Customer.id == customer_id)
    if service_area_id:
        query = query.filter(Customer.service_area_id == service_area_id)
    return query.first()


@meter_reading_bp.route("/staff/meter-readings")
@login_required
@role_required("Staff")
def list_readings():
    page = request.args.get("page", 1, type=int)
    per_page = request.args.get("per_page", 25, type=int)
    allowed_per_page = {10, 25, 50, 100}
    if per_page not in allowed_per_page:
        per_page = 25

    staff_user = current_staff_user()
    service_area_id = current_staff_service_area_id()

    query = _apply_filters(MeterReading.query, service_area_id).order_by(MeterReading.id.desc())
    pagination = query.paginate(page=page, per_page=per_page, error_out=False, max_per_page=100)

    customer_query = Customer.query.filter(Customer.status == "active")
    if service_area_id:
        customer_query = customer_query.filter(Customer.service_area_id == service_area_id)
    active_customers = customer_query.order_by(Customer.customer_name.asc()).all()

    customer_to_meter = _customer_meter_map(service_area_id)
    service_area_name = (
        staff_user.service_area.area_name
        if staff_user and staff_user.service_area
        else "Todas las zonas (Operación general)"
    )

    return render_template(
        "staff_meter_reading/list.html",
        readings=pagination.items,
        pagination=pagination,
        per_page=per_page,
        allowed_per_page=sorted(allowed_per_page),
        active_customers=active_customers,
        customer_to_meter=customer_to_meter,
        customer_latest=customer_reading_snapshot(),
        default_rate=get_default_water_rate(),
        staff_user=staff_user,
        service_area_name=service_area_name,
    )


@meter_reading_bp.route("/staff/meter-readings/new", methods=["POST"])
@login_required
@role_required("Staff")
def create_reading():
    service_area_id = current_staff_service_area_id()
    customer_id = request.form.get("customer_id", type=int)
    meter_id = request.form.get("meter_id", type=int)
    reading_date = _to_date(request.form.get("reading_date"))
    current_read = request.form.get("current_read_m3", type=float)

    customer = _allowed_customer(service_area_id, customer_id)
    if not customer or not reading_date or current_read is None:
        flash("Cliente, fecha de lectura y lectura actual son obligatorios (dentro de tu zona permitida).", "danger")
        return redirect(url_for("staff_meter_reading.list_readings"))

    if not meter_id:
        meter = Meter.query.filter(Meter.customer_id == customer_id).order_by(Meter.id.asc()).first()
        meter_id = meter.id if meter else None

    if not meter_id:
        flash("Asigna primero un medidor a este cliente antes de registrar la lectura.", "danger")
        return redirect(url_for("staff_meter_reading.list_readings"))

    last_read, rate_per_m3, used_water_m3, amount_due = calculate_reading_values(
        customer_id,
        current_read,
        allow_rate_override=False,
    )

    rec = MeterReading(
        customer_id=customer_id,
        meter_id=meter_id,
        reading_date=reading_date,
        last_read_m3=last_read,
        current_read_m3=current_read,
        used_water_m3=used_water_m3,
        rate_per_m3=rate_per_m3,
        amount_due=amount_due,
    )

    db.session.add(rec)
    db.session.flush()
    sync_invoice_from_reading(rec)
    db.session.commit()
    flash("Lectura de medidor registrada y recibo generado.", "success")
    return redirect(url_for("staff_meter_reading.list_readings"))


@meter_reading_bp.route("/staff/meter-readings/<int:rec_id>/edit", methods=["POST"])
@login_required
@role_required("Staff")
def edit_reading(rec_id):
    service_area_id = current_staff_service_area_id()
    rec = MeterReading.query.get_or_404(rec_id)

    if not _allowed_customer(service_area_id, rec.customer_id):
        flash("No tienes permiso para editar lecturas de otra zona.", "danger")
        return redirect(url_for("staff_meter_reading.list_readings"))

    customer_id = request.form.get("customer_id", type=int)
    meter_id = request.form.get("meter_id", type=int)
    reading_date = _to_date(request.form.get("reading_date"))
    current_read = request.form.get("current_read_m3", type=float)

    customer = _allowed_customer(service_area_id, customer_id)
    if not customer or not reading_date or current_read is None:
        flash("Cliente, fecha de lectura y lectura actual son obligatorios (dentro de tu zona permitida).", "danger")
        return redirect(url_for("staff_meter_reading.list_readings"))

    if not meter_id:
        meter = Meter.query.filter(Meter.customer_id == customer_id).order_by(Meter.id.asc()).first()
        meter_id = meter.id if meter else None

    if not meter_id:
        flash("Asigna primero un medidor a este cliente.", "danger")
        return redirect(url_for("staff_meter_reading.list_readings"))

    last_read, rate_per_m3, used_water_m3, amount_due = calculate_reading_values(
        customer_id,
        current_read,
        exclude_reading_id=rec.id,
        allow_rate_override=False,
    )

    rec.customer_id = customer_id
    rec.meter_id = meter_id
    rec.reading_date = reading_date
    rec.last_read_m3 = last_read
    rec.current_read_m3 = current_read
    rec.used_water_m3 = used_water_m3
    rec.rate_per_m3 = rate_per_m3
    rec.amount_due = amount_due

    sync_invoice_from_reading(rec)
    db.session.commit()
    flash("Lectura actualizada y recibo sincronizado.", "success")
    return redirect(url_for("staff_meter_reading.list_readings"))


@meter_reading_bp.route("/staff/meter-readings/<int:rec_id>/delete", methods=["POST"])
@login_required
@role_required("Staff")
def delete_reading(rec_id):
    service_area_id = current_staff_service_area_id()
    rec = MeterReading.query.get_or_404(rec_id)

    if not _allowed_customer(service_area_id, rec.customer_id):
        flash("No tienes permiso para eliminar lecturas de otra zona.", "danger")
        return redirect(url_for("staff_meter_reading.list_readings"))

    inv = Invoice.query.filter_by(reading_id=rec.id).first()
    if inv:
        has_receipts = Receipt.query.filter_by(invoice_id=inv.id).first()
        if has_receipts:
            flash("No se puede eliminar la lectura porque el recibo asociado ya tiene pagos registrados.", "warning")
            return redirect(url_for("staff_meter_reading.list_readings"))
        db.session.delete(inv)

    db.session.delete(rec)
    db.session.commit()
    flash("Lectura de medidor eliminada correctamente.", "info")
    return redirect(url_for("staff_meter_reading.list_readings"))
