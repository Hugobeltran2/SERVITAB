from datetime import date, datetime
from flask import Blueprint, render_template, request, redirect, url_for, flash

from app.extensions import db
from app.Auth.blueprints.auth.views import login_required, role_required
from app.Admin.blueprints.customer.models import Customer
from app.Admin.blueprints.invoice.models import Invoice
from app.Admin.blueprints.invoice.views import sync_invoice_from_reading
from app.Admin.blueprints.meter_reading.models import MeterReading
from app.Admin.blueprints.receipt.models import Receipt
from app.Staff.helpers import current_staff_service_area_id, current_staff_user

staff_invoice_bp = Blueprint("staff_invoice", __name__, template_folder="templates")


def _today() -> date:
    return date.today()


def _to_date(value):
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        return None


def _allowed_invoice(service_area_id, invoice_id):
    query = Invoice.query.filter(Invoice.id == invoice_id)
    if service_area_id:
        query = query.join(Customer, Customer.id == Invoice.customer_id).filter(
            Customer.service_area_id == service_area_id
        )
    return query.first()


def _apply_filters(q, service_area_id):
    customer_id = request.args.get("customer_id", type=int)
    status = request.args.get("status", type=str)
    invoice_no = request.args.get("invoice_no", type=str)

    if service_area_id:
        q = q.join(Customer, Customer.id == Invoice.customer_id).filter(Customer.service_area_id == service_area_id)

    if customer_id:
        q = q.filter(Invoice.customer_id == customer_id)
    if status:
        q = q.filter(Invoice.status == status)
    if invoice_no:
        like = f"%{invoice_no.strip()}%"
        q = q.filter(Invoice.invoice_no.ilike(like))
    return q


@staff_invoice_bp.route("/staff/invoices")
@login_required
@role_required("Staff")
def list_invoices():
    page = request.args.get("page", 1, type=int)
    per_page = request.args.get("per_page", 25, type=int)
    if per_page not in {10, 25, 50, 100}:
        per_page = 25

    staff_user = current_staff_user()
    service_area_id = current_staff_service_area_id()

    query = _apply_filters(Invoice.query, service_area_id).order_by(Invoice.id.desc())
    pagination = query.paginate(page=page, per_page=per_page, error_out=False, max_per_page=100)

    customer_query = Customer.query.filter(Customer.status == "active")
    if service_area_id:
        customer_query = customer_query.filter(Customer.service_area_id == service_area_id)
    active_customers = customer_query.order_by(Customer.customer_name.asc()).all()

    # Lecturas sin recibo dentro de la zona permitida para permitir generación manual si faltara alguno
    unbilled_query = MeterReading.query.outerjoin(Invoice, Invoice.reading_id == MeterReading.id).filter(
        Invoice.id.is_(None)
    )
    if service_area_id:
        unbilled_query = unbilled_query.join(Customer, Customer.id == MeterReading.customer_id).filter(
            Customer.service_area_id == service_area_id
        )
    unbilled_readings = unbilled_query.order_by(MeterReading.id.desc()).all()

    service_area_name = (
        staff_user.service_area.area_name
        if staff_user and staff_user.service_area
        else "Todas las zonas (Operación general)"
    )

    return render_template(
        "staff_invoice/list.html",
        invoices=pagination.items,
        pagination=pagination,
        per_page=per_page,
        allowed_per_page=[10, 25, 50, 100],
        customers=active_customers,
        unbilled_readings=unbilled_readings,
        staff_user=staff_user,
        service_area_name=service_area_name,
    )


@staff_invoice_bp.route("/staff/invoices/new", methods=["POST"])
@login_required
@role_required("Staff")
def create_invoice():
    service_area_id = current_staff_service_area_id()
    reading_id = request.form.get("reading_id", type=int)

    if not reading_id:
        flash("Selecciona una lectura pendiente para generar su recibo.", "warning")
        return redirect(url_for("staff_invoice.list_invoices"))

    reading = db.session.get(MeterReading, reading_id)
    if not reading:
        flash("La lectura seleccionada no existe.", "danger")
        return redirect(url_for("staff_invoice.list_invoices"))

    if service_area_id and (not reading.customer or reading.customer.service_area_id != service_area_id):
        flash("No tienes permiso para facturar lecturas de otra zona.", "danger")
        return redirect(url_for("staff_invoice.list_invoices"))

    sync_invoice_from_reading(reading)
    db.session.commit()
    flash("Recibo generado correctamente a partir de la lectura.", "success")
    return redirect(url_for("staff_invoice.list_invoices"))


@staff_invoice_bp.route("/staff/invoices/<int:invoice_id>/edit", methods=["POST"])
@login_required
@role_required("Staff")
def edit_invoice(invoice_id):
    service_area_id = current_staff_service_area_id()
    inv = _allowed_invoice(service_area_id, invoice_id)
    if not inv:
        flash("No tienes permiso para editar este recibo o no existe.", "danger")
        return redirect(url_for("staff_invoice.list_invoices"))

    due_date = _to_date(request.form.get("due_date"))
    remarks = (request.form.get("remarks") or "").strip() or None

    if not due_date:
        flash("La fecha de vencimiento es obligatoria.", "danger")
        return redirect(url_for("staff_invoice.list_invoices"))

    inv.due_date = due_date
    inv.remarks = remarks
    db.session.commit()
    flash(f"Recibo {inv.invoice_no} actualizado correctamente.", "success")
    return redirect(url_for("staff_invoice.list_invoices"))


@staff_invoice_bp.route("/staff/invoices/<int:invoice_id>/delete", methods=["POST"])
@login_required
@role_required("Staff")
def delete_invoice(invoice_id):
    service_area_id = current_staff_service_area_id()
    inv = _allowed_invoice(service_area_id, invoice_id)
    if not inv:
        flash("No tienes permiso para eliminar este recibo o no existe.", "danger")
        return redirect(url_for("staff_invoice.list_invoices"))

    if Receipt.query.filter_by(invoice_id=inv.id).first():
        flash("No se puede eliminar el recibo porque ya tiene pagos registrados en caja.", "warning")
        return redirect(url_for("staff_invoice.list_invoices"))

    inv_no = inv.invoice_no
    db.session.delete(inv)
    db.session.commit()
    flash(f"Recibo {inv_no} eliminado correctamente.", "info")
    return redirect(url_for("staff_invoice.list_invoices"))


@staff_invoice_bp.route("/staff/invoices/<int:invoice_id>/print")
@login_required
@role_required("Staff")
def print_invoice(invoice_id):
    service_area_id = current_staff_service_area_id()
    inv = _allowed_invoice(service_area_id, invoice_id)
    if not inv:
        flash("No tienes permiso para ver este recibo o no existe.", "danger")
        return redirect(url_for("staff_invoice.list_invoices"))

    cust = inv.customer
    reading = inv.reading
    meter = reading.meter if (reading and hasattr(reading, "meter")) else None

    return render_template(
        "staff_invoice/invoice_print.html",
        inv=inv,
        cust=cust,
        reading=reading,
        meter=meter,
        today=_today(),
    )
