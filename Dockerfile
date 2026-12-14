# Allerta Consumatori on Azure Container Apps Jobs: hourly run ("giro") and button replies ("risposte").
# The archive and the outputs live on two Azure Files shares mounted on /mnt/data and /mnt/output.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TZ=Europe/Rome \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

WORKDIR /app
COPY pyproject.toml ./
COPY src/ ./src/
COPY config/ ./config/
COPY schede/ ./schede/
COPY fonts/selawik/ /usr/share/fonts/truetype/selawik/
COPY fonts/inconsolata/ /usr/share/fonts/truetype/inconsolata/
COPY fonts/50-segoe-ui-selawik.conf /etc/fonts/conf.d/50-segoe-ui-selawik.conf

# Editable install: the package root (parents[2] of the modules) must be /app.
RUN pip install --no-cache-dir -e . playwright==1.64.0 \
    && apt-get update \
    && apt-get install -y --no-install-recommends fontconfig \
    && python -m playwright install --with-deps chromium \
    && fc-cache -f \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system --gid 10001 allerta \
    && useradd --system --uid 10001 --gid 10001 --no-create-home allerta \
    && mkdir -p /mnt/data /mnt/output \
    && chown allerta:allerta /mnt/data /mnt/output \
    && ln -s /mnt/data /app/dati \
    && ln -s /mnt/output /app/uscite

USER allerta
CMD ["python", "-m", "allerta.cli", "giro"]
