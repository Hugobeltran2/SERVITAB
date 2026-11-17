"""
Configuración de Gunicorn para despliegue en producción de SERVITAB.
"""

import multiprocessing
import os

# Dirección y puerto de escucha
bind = os.environ.get("GUNICORN_BIND", "0.0.0.0:8000")

# Número de workers: 2 * CPUs + 1 o configurable vía variable de entorno
workers = int(os.environ.get("GUNICORN_WORKERS", multiprocessing.cpu_count() * 2 + 1))
threads = int(os.environ.get("GUNICORN_THREADS", 2))
worker_class = "gthread"

# Tiempos de espera y ciclos de vida
timeout = int(os.environ.get("GUNICORN_TIMEOUT", 120))
keepalive = 5
max_requests = 1000
max_requests_jitter = 50

# Logs de acceso y errores (salida estándar para Docker / systemd)
accesslog = "-"
errorlog = "-"
loglevel = os.environ.get("LOG_LEVEL", "info")

# Identificación de proceso
proc_name = "servitab_water_app"
