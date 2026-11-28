# ── Stage 1: build the React frontend ─────────────────────────────────────────
FROM node:26-alpine AS frontend
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build            # → /app/static

# ── Stage 2: Python + Asterisk runtime ────────────────────────────────────────
FROM python:3.15-alpine3.24 AS runtime

ARG VERSION=dev
LABEL org.opencontainers.image.title="DialDeck" \
      org.opencontainers.image.description="Your SIP phone in any browser. Login, accounts, and a built-in WebRTC to SIP gateway." \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.version="${VERSION}"

# Asterisk is the hidden media engine: WebRTC (browser) <-> plain SIP/RTP (your PBX).
RUN apk add --no-cache tini asterisk asterisk-opus asterisk-srtp

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --root-user-action=ignore -r requirements.txt

COPY backend/ ./backend/
COPY --from=frontend /app/static ./static/
COPY docker/ast /usr/local/bin/ast

RUN adduser -D -u 1000 dialdeck \
    && mkdir -p /data \
    && chown dialdeck:dialdeck /data

ENV DIALDECK_VERSION=${VERSION} \
    DATA_DIR=/data \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

USER dialdeck
VOLUME ["/data"]
# 8000/tcp web + API + phone WebSocket; 10000-10099/udp call audio (RTP_START..RTP_END)
EXPOSE 8000 10000-10099/udp

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"

# tini reaps Asterisk and forwards signals so calls hang up cleanly on stop.
ENTRYPOINT ["/sbin/tini", "--"]
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
