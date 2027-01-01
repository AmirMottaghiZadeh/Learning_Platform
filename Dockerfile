FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DJANGO_SETTINGS_MODULE=config.settings.production \
    ALLOWED_HOSTS=localhost \
    SECURE_SSL_REDIRECT=False \
    SECURE_HSTS_SECONDS=0

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends tini postgresql-client libexpat1 libxrender1 libxext6 libx11-6 libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt .
COPY backend/check_queue_dependencies.py .
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt \
    && pip check \
    && python check_queue_dependencies.py

# Token counting must never download a vocabulary at request time: a worker
# without egress blocked for minutes on this. Bake cl100k_base into the image.
ENV TIKTOKEN_CACHE_DIR=/app/.cache/tiktoken
RUN mkdir -p "$TIKTOKEN_CACHE_DIR" \
    && python -c "import tiktoken; tiktoken.get_encoding('cl100k_base')" \
    && test -s "$TIKTOKEN_CACHE_DIR/9b5ad71b2ce5302211f9c61530b329a4922fc6a4"

# Fail the build if the RDKit drawing runtime cannot load on the slim image.
RUN python -c "from rdkit.Chem.Draw import rdMolDraw2D; rdMolDraw2D.MolDraw2DSVG(640, 360)"
RUN python -c "from weasyprint import HTML; assert HTML(string='<p>PDF runtime check</p>').write_pdf().startswith(b'%PDF')"

COPY backend/ .

# The executable bit can be lost depending on how the platform fetches the repo
# (a zip archive drops Unix modes); set it here and invoke via bash so the entry
# point runs regardless.
RUN chmod +x docker-start.sh web-start.sh release.sh build.sh

RUN DJANGO_SETTINGS_MODULE=config.settings.local python manage.py collectstatic --no-input

EXPOSE 8000

# Reap orphaned child processes and forward termination to the runtime manager.
ENTRYPOINT ["/usr/bin/tini", "--"]
# Run migrations once, then the selected web/worker service role.
CMD ["bash", "docker-start.sh"]
