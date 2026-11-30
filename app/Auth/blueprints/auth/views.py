from flask import Blueprint, render_template, request, redirect, url_for, flash, session
from functools import wraps
from app.extensions import db
from .models import User

auth_bp = Blueprint("auth", __name__, template_folder="templates", static_folder="static")


def _normalize_role(value):
    return (value or "").strip().lower()


def _dashboard_for_role(role):
    role_key = _normalize_role(role)
    if role_key == "admin":
        return redirect(url_for("main.admin_dashboard"))
    if role_key == "staff":
        return redirect(url_for("staff_main.staff_profile"))
    if role_key == "counter":
        return redirect(url_for("counter_receipt.list_receipts"))
    if role_key == "user":
        return redirect(url_for("user_pipa.list_pipas"))
    return redirect(url_for("auth.login"))


# ---------- Guards (reuse these on your dashboards) ----------
def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("user_id"):
            return redirect(url_for("auth.login"))
        return fn(*args, **kwargs)
    return wrapper


def role_required(*roles):
    allowed_roles = {_normalize_role(role) for role in roles}

    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if not session.get("user_id"):
                return redirect(url_for("auth.login"))
            if _normalize_role(session.get("role")) not in allowed_roles:
                flash("Acceso denegado.", "danger")
                return redirect(url_for("auth.login"))
            return fn(*args, **kwargs)
        return wrapper
    return decorator
# -------------------------------------------------------------


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user_id"):
        return _dashboard_for_role(session.get("role"))

    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""

        user = User.query.filter_by(username=username).first()

        if user and user.check_password(password):
            session["user_id"] = user.id
            session["username"] = user.username
            session["role"] = user.role
            flash("¡Inicio de sesión exitoso!", "success")
            return _dashboard_for_role(user.role)

        flash("Usuario o contraseña inválidos.", "danger")

    return render_template("auth/login.html")



@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if session.get("user_id"):
        return _dashboard_for_role(session.get("role"))

    from app.Admin.blueprints.service_area.models import ServiceArea
    areas = ServiceArea.query.order_by(ServiceArea.area_code).all()

    if request.method == "POST":
        full_name = (request.form.get("full_name") or "").strip()
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        confirm_password = request.form.get("confirm_password") or ""
        phone = (request.form.get("phone") or "").strip() or None
        role = (request.form.get("role") or "").strip()
        service_area_id = request.form.get("service_area_id") or None

        # --- Validaciones ---
        if not full_name or not username or not password or not role:
            flash("Todos los campos obligatorios (*) deben completarse.", "danger")
            return render_template("auth/register.html", areas=areas)

        if len(username) < 3:
            flash("El nombre de usuario debe tener al menos 3 caracteres.", "danger")
            return render_template("auth/register.html", areas=areas)

        if len(password) < 6:
            flash("La contraseña debe tener al menos 6 caracteres.", "danger")
            return render_template("auth/register.html", areas=areas)

        if password != confirm_password:
            flash("Las contraseñas no coinciden.", "danger")
            return render_template("auth/register.html", areas=areas)

        if role not in ("User", "Staff", "Counter"):
            flash("Rol inválido. Seleccione Usuario, Personal Operativo o Cajero.", "danger")
            return render_template("auth/register.html", areas=areas)

        if User.query.filter_by(username=username).first():
            flash("El nombre de usuario ya está registrado. Elija otro.", "warning")
            return render_template("auth/register.html", areas=areas)

        # Validar service_area_id
        if service_area_id:
            try:
                service_area_id = int(service_area_id)
                if not ServiceArea.query.get(service_area_id):
                    service_area_id = None
            except (ValueError, TypeError):
                service_area_id = None

        # --- Crear usuario ---
        new_user = User(
            full_name=full_name,
            username=username,
            phone=phone,
            role=role,
            service_area_id=service_area_id,
        )
        new_user.set_password(password)
        db.session.add(new_user)
        db.session.commit()

        flash(f"¡Cuenta creada exitosamente! Bienvenido(a), {full_name}. Inicie sesión.", "success")
        return redirect(url_for("auth.login"))

    return render_template("auth/register.html", areas=areas)


@auth_bp.route("/logout")
def logout():
    session.clear()
    flash("Sesión cerrada correctamente.", "info")
    return redirect(url_for("auth.login"))
