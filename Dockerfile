FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ECLIPSE_DATA_DIR=/data

WORKDIR /app
COPY pyproject.toml README.md eclipse_cli.py eclipse_data.py ./
RUN pip install --no-cache-dir . && \
    eclipse --version && \
    eclipse --help >/dev/null

WORKDIR /work
ENTRYPOINT ["eclipse"]
CMD ["--help"]
