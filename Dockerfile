# syntax=docker/dockerfile:1

# ============================================================
# Stage 1 — build the wheel (with bundled data)
# ============================================================
FROM python:3.12-slim AS builder

WORKDIR /build
COPY pyproject.toml MANIFEST.in LICENSE README.md eclipse_cli.py setup.py ./

ARG ECLIPSE_DATA_URL="https://github.com/bbeckley-hub/argus-data/releases/download/eclipse-data-v1.0.0/eclipse-data.zip"
ARG ECLIPSE_DATA_SHA256="3ddaf55860f5c4bde86cb503e8572ac9c4f34a31195d2870e0dda1967dc79e5e"
RUN apt-get update && \
    apt-get install -y --no-install-recommends ca-certificates curl unzip && \
    curl -fsSL "$ECLIPSE_DATA_URL" -o /tmp/eclipse-data.zip && \
    echo "$ECLIPSE_DATA_SHA256  /tmp/eclipse-data.zip" | sha256sum -c - && \
    mkdir -p data && unzip -q /tmp/eclipse-data.zip -d data && \
    rm /tmp/eclipse-data.zip && \
    test -f data/master/eclipse_master.tsv.gz && \
    test -f data/DATA_VERSION.gz && \
    test -f data/mlst/mlst_all.tsv.gz && \
    test -f data/serotype/serotype_all.tsv.gz && \
    test -f data/gene_annotation/amr_all.tsv.gz || \
    (echo "ERROR: downloaded ECLIPSE data is incomplete" && exit 1)

RUN pip install --no-cache-dir build && \
    ECLIPSE_REQUIRE_DATA=1 python -m build --wheel && \
    python -c "import glob, zipfile, sys; \
w = glob.glob('dist/*.whl')[0]; \
f = zipfile.ZipFile(w); \
n = sum(1 for x in f.namelist() if 'share/eclipse/data' in x); \
print(f'Data files in wheel: {n}'); \
sys.exit(0 if n >= 15 else 1)"

# ============================================================
# Stage 2 — runtime
# ============================================================
FROM python:3.12-slim

LABEL org.opencontainers.image.title="eclipse-cli" \
      org.opencontainers.image.description="Command-line interface for querying the ECLIPSE Escherichia coli genomic surveillance database (data bundled)" \
      org.opencontainers.image.authors="Brown Beckley <brownbeckley94@gmail.com>" \
      org.opencontainers.image.source="https://github.com/bbeckley-hub/eclipse-cli" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.version="0.1.0" \
      org.opencontainers.image.documentation="https://argus-db.org/eclipse/"

# NCBI datasets CLI for downstream downloads
ARG NCBI_DATASETS_SHA256="d6e4834bd18fdadec7bc850b497ffd64f82a606c0189d9fda60c59ed84ab917b"
RUN apt-get update && \
    apt-get install -y --no-install-recommends ca-certificates curl unzip && \
    curl -fsSL "https://ftp.ncbi.nlm.nih.gov/pub/datasets/command-line/v2/linux-amd64/datasets" \
        -o /usr/local/bin/datasets && \
    echo "$NCBI_DATASETS_SHA256  /usr/local/bin/datasets" | sha256sum -c - && \
    chmod +x /usr/local/bin/datasets && \
    apt-get clean && rm -rf /var/lib/apt/lists/*

COPY --from=builder /build/dist/*.whl /tmp/
RUN ls -lh /tmp/*.whl && \
    unzip -l /tmp/*.whl | grep -c "share/eclipse/data" && \
    pip install --no-cache-dir /tmp/*.whl && rm -f /tmp/*.whl

# Confirm every data subdirectory landed
RUN test -d /usr/local/share/eclipse/data/master && \
    test -d /usr/local/share/eclipse/data/mlst && \
    test -d /usr/local/share/eclipse/data/chtype && \
    test -d /usr/local/share/eclipse/data/serotype && \
    test -d /usr/local/share/eclipse/data/phylogroup && \
    test -d /usr/local/share/eclipse/data/accessions && \
    test -d /usr/local/share/eclipse/data/gene_annotation && \
    test -d /usr/local/share/eclipse/data/metadata || \
    (echo "Data bundle incomplete — check setup.py data-file entries" && exit 1)

# Smoke tests against data v1.0.0 golden counts
RUN eclipse --serotype O25:H4 --count --quiet > /tmp/c1.txt && \
    test -s /tmp/c1.txt && \
    test "$(cat /tmp/c1.txt | tr -d ',')" = "3888" || \
    (echo "Smoke test 1 failed: got '$(cat /tmp/c1.txt)', expected 3888" && exit 1)

RUN eclipse --st 131 --count --quiet > /tmp/c2.txt && \
    test -s /tmp/c2.txt && \
    test "$(cat /tmp/c2.txt | tr -d ',')" = "4650" || \
    (echo "Smoke test 2 failed: got '$(cat /tmp/c2.txt)', expected 4650" && exit 1)

RUN eclipse --version --quiet 2>&1 | grep -q "Data version: 1.0.0" || \
    (echo "Smoke test 3 failed: --version does not show data version 1.0.0" && exit 1)

RUN rm -f /tmp/c1.txt /tmp/c2.txt

COPY entrypoint.sh /usr/local/bin/eclipse-entrypoint
RUN chmod +x /usr/local/bin/eclipse-entrypoint

WORKDIR /work
ENTRYPOINT ["eclipse-entrypoint"]
CMD ["--version"]
