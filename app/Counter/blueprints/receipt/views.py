from datetime import date

from flask import Blueprint, flash, redirect, render_template, request, url_for
from sqlalchemy import func

from app.Auth.blueprints.auth.views import login_required, role_required
from app.Admin.blueprints.customer.models import Customer
from app.Admin.blueprints.invoice.models import Invoice
from app.Admin.blueprints.receipt.models import Receipt
from app.Admin.blueprints.service_area.models import ServiceArea
from app.extensions import db
from app.utils.billing import apply_invoice_payment

counter_receipt_bp = Blueprint("counter_receipt", __name__, template_folder="templates")

PAYMENT_METHODS = {
    "cash": "Efectivo (Caja SERVITAB)",
    "card": "Tarjeta Bancaria (TPV)",
    "spei": "Transferencia SPEI",
    "oxxo": "Tiendas OXXO / Conveniencia",
    "portal": "Portal en Línea SERVITAB",
}

SCOPE_ALL_CUSTOMERS = "all_customers"
SCOPE_SERVICE_AREA = "service_area"
SCOPE_ONE_CUSTOMER = "one_customer"


def _today() -> date:
    return date.today()


def _normalize_scope(scope: str | None) -> str:
    if scope in (SCOPE_ALL_CUSTOMERS, SCOPE_SERVICE_AREA, SCOPE_ONE_CUSTOMER):
        return scope
    return SCOPE_ONE_CUSTOMER


def _normalize_payment_method(value: str | None) -> str:
    value = (value or "cash").strip().lower()
    return value if value in PAYMENT_METHODS else "cash"


def _customer_query(service_area_id: int | None):
    query = Customer.query.filter(Customer.status == "active")
    if service_area_id:
        query = query.filter(Customer.service_area_id == service_area_id)
    return query.order_by(Customer.customer_name.asc())


def _customer_summary_rows(service_area_id: int | None):
    query = (
        db.session.query(
            Customer,
            func.count(Invoice.id).label("invoice_count"),
            func.coalesce(func.sum(Invoice.amount), 0).label("total_amount"),
            func.coalesce(func.sum(Invoice.amount_paid), 0).label("total_paid"),
            func.coalesce(func.sum(Invoice.balance_due), 0).label("total_balance"),
        )
        .outerjoin(Invoice, Invoice.customer_id == Customer.id)
        .filter(Customer.status == "active")
    )
    if service_area_id:
        query = query.filter(Customer.service_area_id == service_area_id)
    rows = query.group_by(Customer.id).order_by(Customer.customer_name.asc()).all()

    summaries = []
    for customer, invoice_count, total_amount, total_paid, total_balance in rows:
        summaries.append(
            {
                "customer": customer,
                "customer_id": customer.id,
                "customer_code": customer.customer_id,
                "customer_name": customer.customer_name,
                "service_area_name": customer.service_area.area_name if customer.service_area else "",
                "invoice_count": int(invoice_count or 0),
                "total_amount": float(total_amount or 0),
                "total_paid": float(total_paid or 0),
                "total_balance": float(total_balance or 0),
            }
        )
    return summaries


def _customer_outstanding_invoices(customer_id: int):
    return (
        Invoice.query
        .filter(Invoice.customer_id == customer_id)
        .filter(Invoice.balance_due > 0)
        .order_by(Invoice.issue_date.asc(), Invoice.id.asc())
        .all()
    )


def _invoice_total_receipts(invoice: Invoice, exclude_receipt_id: int | None = None) -> float:
    query = Receipt.query.filter(Receipt.invoice_id == invoice.id)
    if exclude_receipt_id is not None:
        query = query.filter(Receipt.id != exclude_receipt_id)
    total = 0.0
    for receipt in query.all():
        total += float(receipt.amount_paid or 0)
    return round(total, 2)


def _recalculate_invoice_receipts(invoice: Invoice) -> tuple[float, float]:
    receipts = (
        Receipt.query
        .filter(Receipt.invoice_id == invoice.id)
        .order_by(Receipt.payment_date.asc(), Receipt.id.asc())
        .all()
    )
    invoice_amount = round(float(invoice.amount or 0), 2)
    running_balance = invoice_amount
    total_paid = 0.0

    for receipt in receipts:
        paid = round(float(receipt.amount_paid or 0), 2)
        receipt.balance_before = round(max(running_balance, 0.0), 2)
        running_balance = round(max(running_balance - paid, 0.0), 2)
        receipt.balance_after = running_balance
        total_paid = round(total_paid + paid, 2)

    invoice.amount_paid = round(min(total_paid, invoice_amount), 2)
    invoice.balance_due = round(max(invoice_amount - float(invoice.amount_paid or 0), 0.0), 2)
    if invoice.balance_due <= 0:
        invoice.status = "paid"
    elif invoice.amount_paid > 0:
        invoice.status = "partial"
    else:
        invoice.status = "unpaid"
    return total_paid, running_balance


def _collect_customer_receipts(customer_id: int, payment_amount: float, payment_method: str, remarks: str):
    invoices = _customer_outstanding_invoices(customer_id)
    if not invoices:
        return [], 0.0, 0.0

    total_outstanding = round(sum(float(inv.balance_due or 0) for inv in invoices), 2)
    if payment_amount <= 0:
        raise ValueError("Ingresa un monto de pago válido mayor a 0.")
    if payment_amount > total_outstanding:
        raise ValueError(f"El monto excede el saldo pendiente del cliente (${total_outstanding:.2f} MXN).")

    remaining = round(payment_amount, 2)
    created_receipts = []
    applied_total = 0.0

    for invoice in invoices:
        if remaining <= 0:
            break
        applied, before, after, _ = apply_invoice_payment(invoice, remaining)
        if applied <= 0:
            continue

        receipt = Receipt(
            invoice_id=invoice.id,
            customer_id=customer_id,
            amount_paid=applied,
            balance_before=before,
            balance_after=after,
            payment_method=payment_method,
            payment_date=_today(),
            remarks=remarks or None,
        )
        db.session.add(receipt)
        created_receipts.append(receipt)
        remaining = round(remaining - applied, 2)
        applied_total = round(applied_total + applied, 2)

    return created_receipts, applied_total, round(max(total_outstanding - applied_total, 0.0), 2)


def _collect_area_receipts(service_area_id: int | None, payment_method: str, remarks: str):
    customers = _customer_query(service_area_id).all()
    created_receipts = []
    applied_total = 0.0
    customer_count = 0

    for customer in customers:
        invoices = _customer_outstanding_invoices(customer.id)
        if not invoices:
            continue
        customer_had_payment = False
        for invoice in invoices:
            due = round(float(invoice.balance_due or 0), 2)
            if due <= 0:
                continue
            applied, before, after, _ = apply_invoice_payment(invoice, due)
            if applied <= 0:
                continue
            receipt = Receipt(
                invoice_id=invoice.id,
                customer_id=customer.id,
                amount_paid=applied,
                balance_before=before,
                balance_after=after,
                payment_method=payment_method,
                payment_date=_today(),
                remarks=remarks or None,
            )
            db.session.add(receipt)
            created_receipts.append(receipt)
            applied_total = round(applied_total + applied, 2)
            customer_had_payment = True
        if customer_had_payment:
            customer_count += 1

    return created_receipts, applied_total, customer_count


@counter_receipt_bp.route("/counter/receipts")
@login_required
@role_required("Counter")
def list_receipts():
    service_area_id = request.args.get("service_area_id", type=int)
    customer_id = request.args.get("customer_id", type=int)
    scope = _normalize_scope(request.args.get("scope"))

    service_areas = ServiceArea.query.order_by(ServiceArea.area_name.asc()).all()
    customers = _customer_query(service_area_id).all()
    customer_summary_rows = _customer_summary_rows(None)

    selected_customer = (
        Customer.query.filter(Customer.id == customer_id, Customer.status == "active").first()
        if customer_id else None
    )
    selected_invoices = (
        Invoice.query.filter(Invoice.customer_id == selected_customer.id)
        .order_by(Invoice.issue_date.desc(), Invoice.id.desc()).all()
        if selected_customer else []
    )
    selected_summary = (
        next((row for row in customer_summary_rows if row["customer_id"] == selected_customer.id), None)
        if selected_customer else None
    )

    recent_receipts = (
        Receipt.query
        .order_by(Receipt.payment_date.desc(), Receipt.id.desc())
        .limit(50)
        .all()
    )

    return render_template(
        "counter_receipt/list.html",
        service_areas=service_areas,
        customers=customers,
        customer_summary_rows=customer_summary_rows,
        selected_customer=selected_customer,
        selected_invoices=selected_invoices,
        selected_summary=selected_summary,
        recent_receipts=recent_receipts,
        payment_methods=PAYMENT_METHODS,
        scope=scope,
        service_area_id=service_area_id,
        customer_id=customer_id,
    )


@counter_receipt_bp.route("/counter/receipts/create", methods=["POST"])
@login_required
@role_required("Counter")
def create_receipts():
    service_area_id = request.form.get("service_area_id", type=int)
    scope = _normalize_scope(request.form.get("scope"))
    customer_id = request.form.get("customer_id", type=int)
    payment_method = _normalize_payment_method(request.form.get("payment_method"))
    remarks = (request.form.get("remarks") or "").strip()

    if scope == SCOPE_ALL_CUSTOMERS:
        created_receipts, applied_total, customer_count = _collect_area_receipts(None, payment_method, remarks)
        if not created_receipts:
            flash("No hay saldos pendientes por cobrar.", "warning")
            return redirect(url_for("counter_receipt.list_receipts"))
        db.session.commit()
        flash(f"Se registraron {len(created_receipts)} recibos por ${applied_total:.2f} MXN ({customer_count} clientes).", "success")
        return redirect(url_for("counter_receipt.list_receipts"))

    if scope == SCOPE_SERVICE_AREA:
        if not service_area_id:
            flash("Selecciona un sector para realizar el cobro por zona.", "danger")
            return redirect(url_for("counter_receipt.list_receipts"))
        created_receipts, applied_total, customer_count = _collect_area_receipts(service_area_id, payment_method, remarks)
        if not created_receipts:
            flash("No hay saldos pendientes en el sector seleccionado.", "warning")
            return redirect(url_for("counter_receipt.list_receipts", service_area_id=service_area_id, scope=SCOPE_SERVICE_AREA))
        db.session.commit()
        flash(f"Se registraron {len(created_receipts)} recibos por ${applied_total:.2f} MXN ({customer_count} clientes).", "success")
        return redirect(url_for("counter_receipt.list_receipts", service_area_id=service_area_id, scope=SCOPE_SERVICE_AREA))

    if not customer_id:
        flash("Selecciona un cliente para registrar el pago.", "danger")
        return redirect(url_for("counter_receipt.list_receipts"))

    try:
        amount_paid = float(request.form.get("amount_paid", 0) or 0)
    except (TypeError, ValueError):
        amount_paid = 0.0

    try:
        created_receipts, applied_total, remaining_after = _collect_customer_receipts(
            customer_id=customer_id,
            payment_amount=amount_paid,
            payment_method=payment_method,
            remarks=remarks,
        )
    except ValueError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("counter_receipt.list_receipts", customer_id=customer_id))

    if not created_receipts:
        flash("El cliente seleccionado no tiene recibos con saldo pendiente.", "warning")
        return redirect(url_for("counter_receipt.list_receipts", customer_id=customer_id))

    db.session.commit()
    flash(
        f"Pago registrado por ${applied_total:.2f} MXN ({len(created_receipts)} comprobante(s)). Saldo restante: ${remaining_after:.2f} MXN.",
        "success",
    )
    return redirect(url_for("counter_receipt.list_receipts", customer_id=customer_id))


@counter_receipt_bp.route("/counter/receipts/<int:receipt_id>/edit", methods=["POST"])
@login_required
@role_required("Counter")
def edit_receipt(receipt_id: int):
    receipt = Receipt.query.get_or_404(receipt_id)
    invoice = receipt.invoice

    try:
        amount_paid = float(request.form.get("amount_paid", 0) or 0)
    except (TypeError, ValueError):
        amount_paid = 0.0

    if amount_paid <= 0:
        flash("Ingresa un monto de pago válido mayor a 0.", "danger")
        return redirect(url_for("counter_receipt.list_receipts"))

    other_receipts_total = _invoice_total_receipts(invoice, exclude_receipt_id=receipt.id)
    invoice_capacity = round(float(invoice.amount or 0) - other_receipts_total, 2)
    if amount_paid > invoice_capacity:
        flash(f"El monto no puede superar el saldo pendiente de la factura (máximo ${invoice_capacity:.2f} MXN).", "danger")
        return redirect(url_for("counter_receipt.list_receipts"))

    payment_date_raw = (request.form.get("payment_date") or "").strip()
    try:
        payment_date = date.fromisoformat(payment_date_raw) if payment_date_raw else receipt.payment_date
    except ValueError:
        flash("Ingresa una fecha de pago válida.", "danger")
        return redirect(url_for("counter_receipt.list_receipts"))

    receipt.amount_paid = round(amount_paid, 2)
    receipt.payment_method = _normalize_payment_method(request.form.get("payment_method"))
    receipt.payment_date = payment_date
    receipt.remarks = (request.form.get("remarks") or "").strip() or None

    _recalculate_invoice_receipts(invoice)
    db.session.commit()

    flash(f"Comprobante {receipt.receipt_no} actualizado correctamente.", "success")
    return redirect(url_for("counter_receipt.list_receipts"))


@counter_receipt_bp.route("/counter/receipts/<int:receipt_id>/delete", methods=["POST"])
@login_required
@role_required("Counter")
def delete_receipt(receipt_id: int):
    receipt = Receipt.query.get_or_404(receipt_id)
    invoice = receipt.invoice
    receipt_no = receipt.receipt_no

    db.session.delete(receipt)
    db.session.flush()
    _recalculate_invoice_receipts(invoice)
    db.session.commit()

    flash(f"Comprobante {receipt_no} eliminado y saldos recalculados.", "info")
    return redirect(url_for("counter_receipt.list_receipts"))


@counter_receipt_bp.route("/counter/receipts/<int:receipt_id>/print")
@login_required
@role_required("Counter")
def print_receipt(receipt_id: int):
    receipt = Receipt.query.get_or_404(receipt_id)
    return render_template(
        "counter_receipt/receipt_print.html",
        receipt=receipt,
        inv=receipt.invoice,
        cust=receipt.customer,
        payment_method_label=PAYMENT_METHODS.get(receipt.payment_method or "", "Efectivo"),
        today=_today(),
    )
