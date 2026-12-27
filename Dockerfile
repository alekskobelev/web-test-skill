FROM node:26-bookworm-slim@sha256:91800df00693b328158b9ed5ed77eb28d63afdba500fed37789eed57dc17e214

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    WEBTEST_RUNS_DIR=/app/web-test-runs

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends python3 ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && npm install -g @playwright/cli@0.1.27 \
    && playwright-cli install-browser chromium \
    && npm cache clean --force

COPY --chown=node:node . /app

RUN mkdir -p /app/web-test-runs && chown -R node:node /app/web-test-runs

USER node

CMD ["python3", "-B", "scripts/webtest.py", "doctor"]
