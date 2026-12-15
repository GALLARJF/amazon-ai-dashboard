# Amazon Pro Intelligence — imagen de aplicación y herramientas de recuperación
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 AMAZON_PRO_BIND=0.0.0.0 PORT=10000
RUN useradd --create-home --uid 10001 app && mkdir -p /data && chown app /data
WORKDIR /app
COPY requirements-ops.txt requirements-ci-hashes.txt /app/
RUN pip install --no-cache-dir --require-hashes --only-binary=:all: -r requirements-ci-hashes.txt
COPY --chown=app . /app
RUN mkdir -p /app/data && chown app /app /app/data   # el servidor crea /app/data al arrancar (lo reveló el CI real)
USER app
EXPOSE 10000
CMD ["python", "server.py"]
