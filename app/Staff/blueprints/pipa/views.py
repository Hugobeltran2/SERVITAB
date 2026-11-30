from datetime import datetime
from flask import Blueprint, render_template, request, redirect, url_for, flash
from sqlalchemy import or_

from app.extensions import db
from app.Auth.blueprints.auth.views import login_required, role_required
from app.Staff.helpers import current_staff_user, current_staff_service_area_id
from app.Admin.blueprints.storage_tank.models import StorageTank
from app.User.blueprints.pipa.models import PipaRequest, PIPA_STATUSES

staff_pipa_bp = Blueprint("staff_pipa", __name__, template_folder="templates")


@staff_pipa_bp.route("/staff/pipas")
@login_required
@role_required("Staff")
def list_pipas():
    staff_user = current_staff_user()
    area_id = current_staff_service_area_id()

    q_text = (request.args.get("q") or "").strip()
    status_filter = (request.args.get("status") or "").strip()
    page = request.args.get("page", 1, type=int)
    per_page = request.args.get("per_page", 25, type=int)
    if per_page not in (10, 25, 50):
        per_page = 25

    query = PipaRequest.query
    if area_id:
        query = query.filter(PipaRequest.service_area_id == area_id)

    if status_filter in PIPA_STATUSES:
        query = query.filter(PipaRequest.status == status_filter)

    if q_text:
        like = f"%{q_text}%"
        query = query.filter(
            or_(
                PipaRequest.folio.ilike(like),
                PipaRequest.requester_name.ilike(like),
                PipaRequest.address.ilike(like),
                PipaRequest.phone.ilike(like),
            )
        )

    pagination = query.order_by(PipaRequest.id.desc()).paginate(
        page=page, per_page=per_page, error_out=False, max_per_page=50
    )

    tanks = StorageTank.query.filter_by(status="Active").order_by(StorageTank.tank_name.asc()).all()

    return render_template(
        "staff_pipa/list.html",
        requests_list=pagination.items,
        pagination=pagination,
        per_page=per_page,
        q_text=q_text,
        status_filter=status_filter,
        statuses=PIPA_STATUSES,
        tanks=tanks,
        service_area_name=staff_user.service_area.area_name if (staff_user and staff_user.service_area) else "Todas las zonas",
    )


@staff_pipa_bp.route("/staff/pipas/<int:req_id>/manage", methods=["POST"])
@login_required
@role_required("Staff")
def manage_pipa(req_id):
    pipa_req = PipaRequest.query.get_or_404(req_id)
    area_id = current_staff_service_area_id()
    if area_id and pipa_req.service_area_id != area_id:
        flash("No tiene permisos para gestionar solicitudes fuera de su sector.", "danger")
        return redirect(url_for("staff_pipa.list_pipas"))

    new_status = (request.form.get("status") or "").strip()
    storage_tank_id = request.form.get("storage_tank_id", type=int) or None
    assigned_unit = (request.form.get("assigned_unit") or "").strip() or None
    driver_name = (request.form.get("driver_name") or "").strip() or None
    staff_notes = (request.form.get("staff_notes") or "").strip() or None

    if new_status not in PIPA_STATUSES:
        flash("Estado inválido.", "danger")
        return redirect(url_for("staff_pipa.list_pipas"))

    if new_status == "En Camino" and not assigned_unit:
        flash("Para despachar ('En Camino') debe indicar la unidad / pipa asignada.", "warning")
        return redirect(url_for("staff_pipa.list_pipas"))

    pipa_req.status = new_status
    pipa_req.storage_tank_id = storage_tank_id
    pipa_req.assigned_unit = assigned_unit
    pipa_req.driver_name = driver_name
    pipa_req.staff_notes = staff_notes

    if new_status == "Entregada" and not pipa_req.delivered_at:
        pipa_req.delivered_at = datetime.now()

    db.session.commit()
    flash(f"Solicitud {pipa_req.folio} actualizada a estado '{new_status}'.", "success")
    return redirect(url_for("staff_pipa.list_pipas"))
