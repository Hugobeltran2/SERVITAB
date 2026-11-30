from datetime import date, datetime
from flask import Blueprint, render_template, request, redirect, url_for, flash, session, abort
from sqlalchemy import func

from app.extensions import db
from app.Auth.blueprints.auth.views import login_required, role_required
from app.Auth.blueprints.auth.models import User
from app.Admin.blueprints.service_area.models import ServiceArea
from .models import (
    PipaRequest,
    PIPA_CAPACITIES,
    PIPA_SERVICE_TYPES,
    PIPA_TARIFFS_MXN,
    calculate_pipa_cost,
)

user_pipa_bp = Blueprint("user_pipa", __name__, template_folder="templates")


def _current_user():
    uid = session.get("user_id")
    if not uid:
        return None
    return User.query.get(uid)


@user_pipa_bp.route("/user/pipas")
@login_required
@role_required("User", "Staff", "Counter", "Admin")
def list_pipas():
    current_user = _current_user()
    if not current_user:
        abort(404)

    status_filter = (request.args.get("status") or "").strip()
    page = request.args.get("page", 1, type=int)
    per_page = request.args.get("per_page", 10, type=int)
    if per_page not in (10, 25, 50):
        per_page = 10

    base_q = PipaRequest.query.filter_by(user_id=current_user.id)
    if status_filter:
        base_q = base_q.filter(PipaRequest.status == status_filter)

    pagination = base_q.order_by(PipaRequest.id.desc()).paginate(
        page=page, per_page=per_page, error_out=False, max_per_page=50
    )

    # Resumen de KPIs del usuario
    all_user_q = PipaRequest.query.filter_by(user_id=current_user.id)
    total_count = all_user_q.count()
    active_count = all_user_q.filter(PipaRequest.status.in_(("Pendiente", "Aprobada", "En Camino"))).count()
    delivered_count = all_user_q.filter(PipaRequest.status == "Entregada").count()
    pending_balance = (
        db.session.query(func.coalesce(func.sum(PipaRequest.estimated_cost), 0))
        .filter(
            PipaRequest.user_id == current_user.id,
            PipaRequest.payment_status == "Pendiente",
            PipaRequest.status != "Cancelada",
        )
        .scalar()
    )

    areas = ServiceArea.query.order_by(ServiceArea.area_code.asc()).all()

    return render_template(
        "user_pipa/list.html",
        current_user=current_user,
        requests_list=pagination.items,
        pagination=pagination,
        per_page=per_page,
        status_filter=status_filter,
        areas=areas,
        capacities=PIPA_CAPACITIES,
        service_types=PIPA_SERVICE_TYPES,
        tariffs=PIPA_TARIFFS_MXN,
        today_str=date.today().isoformat(),
        stats={
            "total": total_count,
            "active": active_count,
            "delivered": delivered_count,
            "pending_balance": float(pending_balance or 0),
        },
    )


@user_pipa_bp.route("/user/pipas/request", methods=["POST"])
@login_required
@role_required("User", "Staff", "Counter", "Admin")
def create_pipa_request():
    current_user = _current_user()
    if not current_user:
        abort(404)

    requester_name = (request.form.get("requester_name") or current_user.full_name or current_user.username).strip()
    phone = (request.form.get("phone") or current_user.phone or "").strip()
    address = (request.form.get("address") or "").strip()
    service_area_id = request.form.get("service_area_id", type=int)
    capacity_liters = request.form.get("capacity_liters", type=int)
    service_type = (request.form.get("service_type") or "Doméstico").strip()
    preferred_date_raw = (request.form.get("preferred_date") or "").strip()
    remarks = (request.form.get("remarks") or "").strip() or None

    if not requester_name or not phone or not address or not service_area_id:
        flash("Por favor complete nombre, teléfono, sector y dirección de entrega.", "danger")
        return redirect(url_for("user_pipa.list_pipas"))

    area = ServiceArea.query.get(service_area_id)
    if not area:
        flash("El sector seleccionado no es válido.", "danger")
        return redirect(url_for("user_pipa.list_pipas"))

    if capacity_liters not in PIPA_CAPACITIES:
        flash("Capacidad de pipa inválida. Seleccione 5,000, 10,000 o 20,000 litros.", "danger")
        return redirect(url_for("user_pipa.list_pipas"))

    if service_type not in PIPA_SERVICE_TYPES:
        service_type = "Doméstico"

    try:
        pref_date = datetime.strptime(preferred_date_raw, "%Y-%m-%d").date() if preferred_date_raw else date.today()
    except ValueError:
        flash("Formato de fecha inválido.", "danger")
        return redirect(url_for("user_pipa.list_pipas"))

    if pref_date < date.today():
        flash("La fecha solicitada no puede ser anterior a hoy.", "danger")
        return redirect(url_for("user_pipa.list_pipas"))

    cost = calculate_pipa_cost(capacity_liters, service_type)

    pipa_req = PipaRequest(
        user_id=current_user.id,
        service_area_id=area.id,
        requester_name=requester_name,
        phone=phone,
        address=address,
        capacity_liters=capacity_liters,
        service_type=service_type,
        preferred_date=pref_date,
        estimated_cost=cost,
        payment_status="Pendiente",
        status="Pendiente",
        remarks=remarks,
    )
    db.session.add(pipa_req)
    db.session.commit()

    flash(
        f"¡Solicitud {pipa_req.folio} registrada correctamente! Costo estimado: ${float(pipa_req.estimated_cost):,.2f} MXN.",
        "success",
    )
    return redirect(url_for("user_pipa.list_pipas"))


@user_pipa_bp.route("/user/pipas/<int:req_id>/cancel", methods=["POST"])
@login_required
@role_required("User", "Staff", "Counter", "Admin")
def cancel_pipa_request(req_id):
    pipa_req = PipaRequest.query.get_or_404(req_id)
    if pipa_req.user_id != session.get("user_id"):
        flash("No tiene permiso para cancelar esta solicitud.", "danger")
        return redirect(url_for("user_pipa.list_pipas"))

    if pipa_req.status != "Pendiente":
        flash("Solo se pueden cancelar solicitudes en estado Pendiente.", "warning")
        return redirect(url_for("user_pipa.list_pipas"))

    pipa_req.status = "Cancelada"
    db.session.commit()
    flash(f"Solicitud {pipa_req.folio} cancelada.", "info")
    return redirect(url_for("user_pipa.list_pipas"))


@user_pipa_bp.route("/user/pipas/<int:req_id>/comprobante")
@login_required
@role_required("User", "Staff", "Counter", "Admin")
def comprobante_pipa(req_id):
    pipa_req = PipaRequest.query.get_or_404(req_id)
    role = (session.get("role") or "").strip().lower()
    if role == "user" and pipa_req.user_id != session.get("user_id"):
        flash("Acceso denegado.", "danger")
        return redirect(url_for("user_pipa.list_pipas"))
    return render_template("user_pipa/comprobante.html", pipa=pipa_req)


@user_pipa_bp.route("/user/profile")
@login_required
@role_required("User", "Staff", "Counter", "Admin")
def user_profile():
    current_user = _current_user()
    if not current_user:
        abort(404)
    return render_template("user_pipa/profile.html", current_user=current_user)
