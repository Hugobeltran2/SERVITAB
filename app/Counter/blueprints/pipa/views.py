from flask import Blueprint, render_template, request, redirect, url_for, flash
from sqlalchemy import or_

from app.extensions import db
from app.Auth.blueprints.auth.views import login_required, role_required
from app.User.blueprints.pipa.models import PipaRequest

counter_pipa_bp = Blueprint("counter_pipa", __name__, template_folder="templates")

PAYMENT_METHODS = ("Efectivo", "Transferencia SPEI", "Tarjeta", "Pago contra entrega")


@counter_pipa_bp.route("/counter/pipas")
@login_required
@role_required("Counter")
def list_pipas():
    q_text = (request.args.get("q") or "").strip()
    pay_filter = (request.args.get("payment_status") or "").strip()
    page = request.args.get("page", 1, type=int)
    per_page = request.args.get("per_page", 25, type=int)
    if per_page not in (10, 25, 50):
        per_page = 25

    query = PipaRequest.query.filter(PipaRequest.status != "Cancelada")
    if pay_filter in ("Pendiente", "Pagado"):
        query = query.filter(PipaRequest.payment_status == pay_filter)
    if q_text:
        like = f"%{q_text}%"
        query = query.filter(
            or_(
                PipaRequest.folio.ilike(like),
                PipaRequest.requester_name.ilike(like),
                PipaRequest.phone.ilike(like),
            )
        )

    pagination = query.order_by(PipaRequest.id.desc()).paginate(
        page=page, per_page=per_page, error_out=False, max_per_page=50
    )

    return render_template(
        "counter_pipa/list.html",
        requests_list=pagination.items,
        pagination=pagination,
        per_page=per_page,
        q_text=q_text,
        pay_filter=pay_filter,
        payment_methods=PAYMENT_METHODS,
    )


@counter_pipa_bp.route("/counter/pipas/<int:req_id>/pay", methods=["POST"])
@login_required
@role_required("Counter")
def pay_pipa(req_id):
    pipa_req = PipaRequest.query.get_or_404(req_id)
    if pipa_req.status == "Cancelada":
        flash("No se puede cobrar una solicitud cancelada.", "warning")
        return redirect(url_for("counter_pipa.list_pipas"))

    if pipa_req.payment_status == "Pagado":
        flash(f"La solicitud {pipa_req.folio} ya se encuentra pagada.", "info")
        return redirect(url_for("counter_pipa.list_pipas"))

    method = (request.form.get("payment_method") or "Efectivo").strip()
    if method not in PAYMENT_METHODS:
        method = "Efectivo"

    pipa_req.payment_status = "Pagado"
    pipa_req.payment_method = method
    db.session.commit()

    flash(
        f"Pago registrado para {pipa_req.folio} (${float(pipa_req.estimated_cost):,.2f} MXN - {method}).",
        "success",
    )
    return redirect(url_for("counter_pipa.list_pipas"))
