# Revenant graveyard: the demo page, /api/graveyard and the yahoo-finance-ichart revenant
# in one container (graveyard spec, Requirement 6).

# Stage 1: build the React page into /web/dist.
FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

# Stage 2: the Python runtime.
FROM python:3.12-slim
WORKDIR /srv/revenant
ENV REVENANT_ROOT=/srv/revenant

COPY pyproject.toml constraints.txt ./
COPY revenant/ revenant/
RUN pip install --no-cache-dir -c constraints.txt .

# Explicit allow-list of committed project files (Requirement 6.2).
COPY tombstones/ tombstones/
COPY evidence/yahoo-finance-ichart/index.json evidence/yahoo-finance-ichart/index.json
COPY crypt/yahoo-finance-ichart/server.py \
     crypt/yahoo-finance-ichart/error-404.html \
     crypt/yahoo-finance-ichart/contract.json \
     crypt/yahoo-finance-ichart/pulse.json \
     crypt/yahoo-finance-ichart/reanimate.json \
     crypt/yahoo-finance-ichart/haunt.json \
     crypt/yahoo-finance-ichart/
COPY crypt/yahoo-finance-ichart/donor/ crypt/yahoo-finance-ichart/donor/
COPY victims/ystockquote/evidence/*.json victims/ystockquote/evidence/
COPY --from=web /web/dist web/dist

CMD ["sh", "-c", "uvicorn revenant.api.app:app --host 0.0.0.0 --port ${PORT:-8000}"]
