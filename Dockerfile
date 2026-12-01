# ── Stage 1: build the React frontend ─────────────────────────────────────────
FROM node:26.13.1-alpine3.24@sha256:6bd9ab43c0ec0190ca7b2d193906cb8b7edf6e7f4afa43ddeccd6452710bffb5 AS frontend
ARG VERSION=dev
ENV DIALDECK_VERSION=${VERSION}
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build            # → /app/static
# Production dependencies and their licence texts, for Settings > About (tools/licenses.py is stdlib-only Python).
COPY tools/licenses.py /tmp/licenses.py
RUN apk add --no-cache python3 \
    && python3 /tmp/licenses.py npm --lock package-lock.json --node-modules node_modules --out /app/licenses-npm.json

# ── Stage 2: Python + Asterisk runtime ────────────────────────────────────────
FROM python:3.15.2-alpine3.24@sha256:0f9552bb28711333da16915ec146f5e6bb44a7fdac9ced15dc17c2e0206346dd AS runtime

ARG VERSION=dev
LABEL org.opencontainers.image.title="DialDeck" \
      org.opencontainers.image.description="Your SIP phone in any browser. Login, accounts, and a built-in WebRTC to SIP gateway." \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.version="${VERSION}"

# Asterisk is the hidden media engine: WebRTC (browser) <-> plain SIP/RTP (your PBX).
# Package versions come from the pinned Alpine 3.24 release (Asterisk 22 LTS). apk can't pin
# exact versions reliably: Alpine drops superseded builds from its mirrors.
# `apk upgrade` pulls in OS security fixes released after the (pinned) base image was built, e.g. OpenSSL.
RUN apk upgrade --no-cache && apk add --no-cache tini asterisk asterisk-opus asterisk-srtp

WORKDIR /app
COPY requirements.txt .
# pip, setuptools and wheel are build tools (and carry their own vendored libraries with CVEs): the app never needs
# them at runtime, so they are removed once the requirements are installed.
RUN pip install --no-cache-dir --root-user-action=ignore --require-hashes -r requirements.txt \
    && (pip uninstall -y --root-user-action=ignore pip setuptools wheel || true) \
    && rm -rf /usr/local/lib/python3.15/site-packages/pip* /usr/local/lib/python3.15/site-packages/setuptools* \
              /usr/local/lib/python3.15/site-packages/wheel* /usr/local/lib/python3.15/site-packages/pkg_resources \
              /usr/local/lib/python3.15/ensurepip /usr/local/bin/pip /usr/local/bin/pip3*

COPY backend/ ./backend/
COPY --from=frontend /app/static ./static/
# The component and licence list the About page reads (python packages, npm packages, apk packages, DialDeck,
# Asterisk). The build fails on an unknown or non-allowlisted server/web licence (OS packages only warn).
ARG VERSION=dev
COPY --from=frontend /app/licenses-npm.json /tmp/licenses-npm.json
COPY tools/licenses.py /tmp/licenses.py
COPY tools/license-texts /tmp/license-texts
COPY LICENSE /tmp/LICENSE
# Written next to static/, not in it: static/ is served without sign-in, the list is behind /api/about/components.
RUN python /tmp/licenses.py build --requirements requirements.txt --npm /tmp/licenses-npm.json \
        --version "${VERSION}" --license-file /tmp/LICENSE --ringtones static/ringtones --fonts static/fonts --texts /tmp/license-texts \
        --out /app/licenses.json \
    && rm -rf /tmp/licenses.py /tmp/licenses-npm.json /tmp/license-texts /tmp/LICENSE
COPY docker/ast docker/entrypoint.sh /usr/local/bin/

RUN adduser -D -u 1000 dialdeck \
    && mkdir -p /data \
    && chown dialdeck:dialdeck /data

ARG COMMIT=
ARG IMAGE_TAG=
ENV DIALDECK_VERSION=${VERSION} \
    DIALDECK_COMMIT=${COMMIT} \
    DIALDECK_IMAGE_TAG=${IMAGE_TAG} \
    DATA_DIR=/data \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    FORWARDED_ALLOW_IPS=127.0.0.1

USER dialdeck
VOLUME ["/data"]
# 8000/tcp web + API + phone WebSocket; 5060 SIP from your PBX (SIP_PORT); 10000-10099/udp call audio
EXPOSE 8000 5060/udp 5060/tcp 10000-10099/udp

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/ready', timeout=4)"

# tini reaps Asterisk and forwards signals so calls hang up cleanly on stop.
# The entrypoint sources an optional /run/dialdeck/env (Helm autoDiscoverExternalIP), then execs the command.
ENTRYPOINT ["/sbin/tini", "--", "/usr/local/bin/entrypoint.sh"]
# X-Forwarded-* headers are trusted only from FORWARDED_ALLOW_IPS (set it to your reverse proxy's IP).
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--ws-max-size", "65536"]
