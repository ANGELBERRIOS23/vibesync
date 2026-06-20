# VibeSync — imagen de producción
FROM python:3.12-slim AS base

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Dependencias primero (mejor cacheo de capas)
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --upgrade pip && pip install .

# Usuario sin privilegios + directorios escribibles (auditoría y estado)
RUN useradd --create-home --uid 10001 vibesync \
    && mkdir -p /app/audit /app/data \
    && chown -R vibesync:vibesync /app/audit /app/data
USER vibesync

# Persistencia (monta volúmenes en estos paths en Easypanel/VPS):
#   /app/audit → auditoría     /app/data → estado + historial + memoria
# Sin el volumen de /app/data, un redeploy BORRA proyectos/invites/tareas/etc.
VOLUME ["/app/audit", "/app/data"]

EXPOSE 8000

# Healthcheck contra el endpoint público
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8000/health').status==200 else 1)"

# 1 solo worker: el estado vive en proceso (persistido a /app/data). Para escalar
# a N réplicas se necesita estado compartido (Postgres/Redis) — ver docs.
CMD ["uvicorn", "vibesync.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
