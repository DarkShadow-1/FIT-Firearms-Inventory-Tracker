FROM python:3.13-slim-trixie

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    FIT_DATA_DIR=/data \
    FIT_BACKUP_DIR=/backups

# WeasyPrint (PDFs) needs Pango; gosu switches from root to the user "fit".
RUN apt-get update && apt-get install -y --no-install-recommends \
        libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 \
        fonts-dejavu-core \
        tzdata gosu \
    && rm -rf /var/lib/apt/lists/*

# FIT runs as this ordinary user, not root. entrypoint.sh starts as root only to fix file
# ownership (/data, /backups), then switches to it. PUID/PGID in .env change its IDs.
RUN groupadd --gid 10001 fit && useradd --uid 10001 --gid fit --create-home --shell /usr/sbin/nologin fit

WORKDIR /srv/fit
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY alembic.ini entrypoint.sh ./
COPY migrations ./migrations
COPY app ./app
COPY LICENSE ./LICENSE.txt
COPY THIRD_PARTY_LICENSES.txt ./
RUN chmod +x entrypoint.sh && mkdir -p /data /backups && chown fit:fit /data /backups

EXPOSE 8000
VOLUME ["/data", "/backups"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz')" || exit 1

ENTRYPOINT ["./entrypoint.sh"]
CMD ["serve"]
