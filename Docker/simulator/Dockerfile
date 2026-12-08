FROM python:3.12-slim-bookworm

RUN apt-get update && apt-get install -y --no-install-recommends \
    gettext libmagic1 libmpg123-0 postgresql-client procps wireless-tools \
    && rm -rf /var/lib/apt/lists/*

COPY requirements-lab.txt /tmp/requirements-lab.txt
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir -r /tmp/requirements-lab.txt

# Use PyNab's original Compose launch scripts from the mounted source snapshot.
RUN for script in run-inits.sh run-pynab.sh run-service.sh run-webserver.sh wait-for-db.sh; do \
        ln -s "/opt/pynab/Docker/nab/$script" "/usr/local/bin/$script"; \
    done \
    && ln -s /bin/false /usr/local/bin/systemctl \
    && mkdir -p /opt/enki-adapter

ENV PATH="/opt/venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /opt/pynab
CMD ["/bin/bash", "/usr/local/bin/run-pynab.sh"]
