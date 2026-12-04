FROM python:3.14.10-slim-bookworm AS package
WORKDIR /build
COPY pyproject.toml README.md ./
COPY src/ ./src/
COPY configs/distribution-constraints.txt configs/skill_registry.json configs/universities.csv configs/site.example.json configs/legacy_sources.json ./configs/
COPY benchmarks/fieldwork/boards.json benchmarks/fieldwork/notices.json benchmarks/fieldwork/legacy_public_index.json benchmarks/fieldwork/field_updates_021.json ./benchmarks/fieldwork/
COPY benchmarks/fieldwork/snu/source.json ./benchmarks/fieldwork/snu/
COPY benchmarks/recruitment_022/notices.json ./benchmarks/recruitment_022/
RUN python -m venv /opt/chiron/venv \
    && /opt/chiron/venv/bin/pip install --no-cache-dir --only-binary=:all: \
        --constraint configs/distribution-constraints.txt '.[mcp]' \
    && /opt/chiron/venv/bin/python -c 'from importlib.metadata import version; assert version("project-chiron") == "0.3.3"'
WORKDIR /opt/chiron
COPY deploy/be-my-agent/seed.py ./
RUN /opt/chiron/venv/bin/python seed.py \
    && chmod 0444 /opt/chiron/public-data/public.sqlite3 \
    && chmod 0555 /opt/chiron/public-data

FROM python:3.14.10-slim-bookworm
LABEL org.opencontainers.image.version="0.3.3" \
      org.opencontainers.image.source="https://github.com/jhchoi0309/Project-CHIRON"
RUN apt-get update \
    && apt-get install -y --no-install-recommends nginx-light \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/chiron
COPY --from=package /opt/chiron/venv/ ./venv/
COPY --from=package /opt/chiron/public-data/ ./public-data/
COPY deploy/be-my-agent/nginx.conf deploy/be-my-agent/start.sh ./
ENV PATH="/opt/chiron/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    CHIRON_FREEZE=1
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=5s --retries=3 \
    CMD ["/opt/chiron/venv/bin/python", "-c", "from urllib.request import urlopen; urlopen('http://127.0.0.1:8000/readyz', timeout=2).close()"]
CMD ["/bin/bash", "/opt/chiron/start.sh"]
