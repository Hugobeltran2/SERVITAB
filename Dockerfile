# ==============================================================================
# Dockerfile para SERVITAB S.A. de C.V. (Villahermosa, Tabasco)
# ==============================================================================

FROM python:3.12-slim

# Evitar escritura de bytecode y buffers de salida
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Instalar dependencias del sistema necesarias para WeasyPrint (PDFs), MySQL y PostgreSQL
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    default-libmysqlclient-dev \
    libpq-dev \
    libpango-1.0-0 \
    libpangoft2-1.0-0 \
    libharfbuzz0b \
    libjpeg-dev \
    libopenjp2-7 \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copiar e instalar dependencias de Python
COPY requirements.txt /app/
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir gunicorn psycopg2-binary && \
    pip install --no-cache-dir -r requirements.txt

# Copiar el código fuente
COPY . /app/

# Exponer el puerto de la aplicación
EXPOSE 8000

# Comando de inicio con Gunicorn
CMD ["gunicorn", "--config", "gunicorn.conf.py", "wsgi:app"]
