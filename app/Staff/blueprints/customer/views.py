from flask import Blueprint, render_template, request, redirect, url_for, flash
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.Auth.blueprints.auth.views import login_required, role_required
from app.Admin.blueprints.customer.models import Customer
from app.Admin.blueprints.service_area.models import ServiceArea
from app.Admin.blueprints.pipeline.models import Pipeline
from app.Staff.helpers import current_staff_service_area_id, current_staff_user

customer_bp = Blueprint("staff_customer", __name__, template_folder="templates")

CUSTOMER_TYPES = [
    ("Doméstico Residencial", "Doméstico Residencial"),
    ("Doméstico Popular", "Doméstico Popular"),
    ("Comercial", "Comercial"),
    ("Industrial", "Industrial"),
]


def _allowed_customer(service_area_id, cust_id):
    if not cust_id:
        return None
    query = Customer.query.filter(Customer.id == cust_id)
    if service_area_id:
        query = query.filter(Customer.service_area_id == service_area_id)
    return query.first()


@customer_bp.route("/staff/customers")
@login_required
@role_required("Staff")
def list_customers():
    page = request.args.get("page", 1, type=int)
    per_page = request.args.get("per_page", 25, type=int)
    allowed_per_page = {10, 25, 50, 100}
    if per_page not in allowed_per_page:
        per_page = 25

    staff_user = current_staff_user()
    service_area_id = current_staff_service_area_id()
    q_text = (request.args.get("q") or "").strip()

    query = Customer.query
    if service_area_id:
        query = query.filter(Customer.service_area_id == service_area_id)

    if q_text:
        like = f"%{q_text}%"
        query = query.filter(
            or_(
                Customer.customer_name.ilike(like),
                Customer.phone.ilike(like),
                Customer.customer_id.ilike(like),
            )
        )

    query = query.order_by(Customer.id.desc())
    pagination = query.paginate(page=page, per_page=per_page, error_out=False, max_per_page=100)

    if service_area_id:
        service_areas = ServiceArea.query.filter(ServiceArea.id == service_area_id).all()
        pipelines = Pipeline.query.filter(
            Pipeline.service_area_id == service_area_id
        ).order_by(Pipeline.line_name.asc()).all()
    else:
        service_areas = ServiceArea.query.order_by(ServiceArea.area_name.asc()).all()
        pipelines = Pipeline.query.order_by(Pipeline.line_name.asc()).all()

    service_area_name = (
        staff_user.service_area.area_name
        if staff_user and staff_user.service_area
        else "Todas las zonas (Operación general)"
    )

    return render_template(
        "staff_customer/list.html",
        customers=pagination.items,
        pagination=pagination,
        per_page=per_page,
        allowed_per_page=sorted(allowed_per_page),
        q_text=q_text,
        staff_user=staff_user,
        staff_service_area_id=service_area_id,
        service_area_name=service_area_name,
        service_areas=service_areas,
        pipelines=pipelines,
        customer_types=CUSTOMER_TYPES,
    )


@customer_bp.route("/staff/customers/new", methods=["POST"])
@login_required
@role_required("Staff")
def create_customer():
    staff_area_id = current_staff_service_area_id()
    form_area_id = request.form.get("service_area_id", type=int)
    target_area_id = staff_area_id if staff_area_id else form_area_id

    supply_line_id = request.form.get("supply_line_id", type=int)
    customer_name = (request.form.get("customer_name") or "").strip()
    customer_type = (request.form.get("customer_type") or "").strip()
    address = (request.form.get("address") or "").strip()
    phone = (request.form.get("phone") or "").strip()
    status = (request.form.get("status") or "active").strip().lower()
    if status not in {"active", "suspended"}:
        status = "active"

    if not target_area_id or not supply_line_id or not customer_name or not customer_type:
        flash("Sector, línea de suministro, nombre completo y tipo de cliente son obligatorios.", "danger")
        return redirect(url_for("staff_customer.list_customers"))

    pipeline = db.session.get(Pipeline, supply_line_id)
    if not pipeline or (staff_area_id and pipeline.service_area_id != staff_area_id):
        flash("La línea de suministro seleccionada no pertenece a tu zona permitida.", "danger")
        return redirect(url_for("staff_customer.list_customers"))

    cust = Customer(
        service_area_id=target_area_id,
        supply_line_id=supply_line_id,
        customer_name=customer_name,
        customer_type=customer_type,
        address=address,
        phone=phone,
        status=status,
    )
    db.session.add(cust)
    db.session.commit()
    flash("Cliente registrado correctamente.", "success")
    return redirect(url_for("staff_customer.list_customers"))


@customer_bp.route("/staff/customers/<int:cust_id>/edit", methods=["POST"])
@login_required
@role_required("Staff")
def edit_customer(cust_id):
    staff_area_id = current_staff_service_area_id()
    cust = _allowed_customer(staff_area_id, cust_id)
    if not cust:
        flash("No tienes permiso para editar este cliente o no existe.", "danger")
        return redirect(url_for("staff_customer.list_customers"))

    form_area_id = request.form.get("service_area_id", type=int)
    target_area_id = staff_area_id if staff_area_id else (form_area_id or cust.service_area_id)
    supply_line_id = request.form.get("supply_line_id", type=int)
    customer_name = (request.form.get("customer_name") or "").strip()
    customer_type = (request.form.get("customer_type") or "").strip()
    address = (request.form.get("address") or "").strip()
    phone = (request.form.get("phone") or "").strip()
    status = (request.form.get("status") or "active").strip().lower()
    if status not in {"active", "suspended"}:
        status = "active"

    if not target_area_id or not supply_line_id or not customer_name or not customer_type:
        flash("Sector, línea de suministro, nombre completo y tipo de cliente son obligatorios.", "danger")
        return redirect(url_for("staff_customer.list_customers"))

    pipeline = db.session.get(Pipeline, supply_line_id)
    if not pipeline or (staff_area_id and pipeline.service_area_id != staff_area_id):
        flash("La línea de suministro seleccionada no pertenece a tu zona permitida.", "danger")
        return redirect(url_for("staff_customer.list_customers"))

    cust.service_area_id = target_area_id
    cust.supply_line_id = supply_line_id
    cust.customer_name = customer_name
    cust.customer_type = customer_type
    cust.address = address
    cust.phone = phone
    cust.status = status

    db.session.commit()
    flash("Cliente actualizado correctamente.", "success")
    return redirect(url_for("staff_customer.list_customers"))


@customer_bp.route("/staff/customers/<int:cust_id>/delete", methods=["POST"])
@login_required
@role_required("Staff")
def delete_customer(cust_id):
    staff_area_id = current_staff_service_area_id()
    cust = _allowed_customer(staff_area_id, cust_id)
    if not cust:
        flash("No tienes permiso para eliminar este cliente o no existe.", "danger")
        return redirect(url_for("staff_customer.list_customers"))

    try:
        db.session.delete(cust)
        db.session.commit()
        flash("Cliente eliminado correctamente.", "info")
    except IntegrityError:
        db.session.rollback()
        flash("No se puede eliminar el cliente porque tiene medidores, lecturas o recibos asociados.", "warning")

    return redirect(url_for("staff_customer.list_customers"))
