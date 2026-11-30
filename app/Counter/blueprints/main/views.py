from flask import Blueprint, redirect, url_for
from app.Auth.blueprints.auth.views import login_required, role_required

counter_main_bp = Blueprint("counter_main", __name__, template_folder="templates")


@counter_main_bp.route("/counter")
@counter_main_bp.route("/counter/dashboard")
@login_required
@role_required("Counter")
def dashboard():
    return redirect(url_for("counter_receipt.list_receipts"))
