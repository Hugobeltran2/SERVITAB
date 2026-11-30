from .main.views import staff_main_bp
from .customer.views import customer_bp
from .meter_reading.views import meter_reading_bp
from .invoice.views import staff_invoice_bp
from .pipa.views import staff_pipa_bp

blueprint_list = [
    staff_main_bp,
    customer_bp,
    meter_reading_bp,
    staff_invoice_bp,
    staff_pipa_bp,
]
