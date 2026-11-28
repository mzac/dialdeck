# Directory fixtures for the E2E run: read-only CardDAV (HTTPS :8443) + LDAP (StartTLS :3389, LDAPS :6636).
# Build context is the repo root (it reuses backend/ldapmin.py). Enabled with `--profile fixtures`.
FROM python:3.15.2-alpine3.24
RUN pip install --no-cache-dir --root-user-action=ignore cryptography==50.0.2
WORKDIR /app
COPY backend/__init__.py backend/ldapmin.py backend/
COPY demo/fixtures/ demo/fixtures/
ENV PYTHONUNBUFFERED=1
CMD ["python", "demo/fixtures/server.py"]
