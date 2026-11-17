#!/usr/bin/env bash
# ==============================================================================
# Script de Despliegue Automatizado para SERVITAB (Villahermosa, Tabasco)
# Uso: ./deploy.sh [docker | vps]
# ==============================================================================

set -euo pipefail

MODE="${1:-docker}"
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_DIR"

echo "=================================================================="
echo "    Iniciando Despliegue de SERVITAB S.A. de C.V. [Modo: $MODE]"
echo "=================================================================="

# 1. Verificar archivo de configuración .env
if [ ! -f .env ]; then
    echo "⚠️  Archivo .env no encontrado. Copiando desde .env.example..."
    cp .env.example .env
    echo "❗ Por favor revisa y ajusta las credenciales en .env antes de continuar."
fi

if [ "$MODE" = "docker" ]; then
    echo "🐳 Desplegando mediante Docker Compose..."
    docker compose down --remove-orphans || true
    docker compose build --pull
    docker compose up -d
    echo "✅ Contenedores levantados con éxito."
    docker compose ps

elif [ "$MODE" = "vps" ]; then
    echo "🖥️  Desplegando en Servidor VPS Linux nativo..."

    # Crear y actualizar entorno virtual
    if [ ! -d ".venv" ]; then
        python3 -m venv .venv
    fi
    source .venv/bin/activate

    echo "📦 Instalando dependencias de producción..."
    pip install --upgrade pip
    pip install gunicorn psycopg2-binary
    pip install -r requirements.txt

    echo "🗄️  Inicializando y precargando base de datos..."
    flask --app app.py init-db
    flask --app app.py seed-villahermosa

    # Reiniciar servicio systemd si existe
    if systemctl is-active --quiet servitab.service; then
        echo "🔄 Reiniciando servicio systemd servitab.service..."
        sudo systemctl restart servitab.service
    else
        echo "ℹ️  Servicio systemd no activo aún. Puedes iniciarlo con:"
        echo "   sudo cp servitab.service /etc/systemd/system/"
        echo "   sudo systemctl daemon-reload && sudo systemctl enable --now servitab.service"
    fi

    # Recargar Nginx si está instalado
    if systemctl is-active --quiet nginx; then
        echo "🔄 Recargando Nginx..."
        sudo nginx -t && sudo systemctl reload nginx
    fi
    echo "✅ Despliegue en VPS completado."
else
    echo "❌ Modo no reconocido: $MODE. Usa 'docker' o 'vps'."
    exit 1
fi

echo "=================================================================="
echo "    ¡Despliegue finalizado con éxito para SERVITAB!"
echo "=================================================================="
