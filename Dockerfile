FROM node:24-alpine AS frontend
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json frontend/index.html frontend/vite.config.js ./
COPY frontend/src ./src
COPY configurations/snippets /build/configurations/snippets
RUN --mount=type=secret,id=build_ca \
    if [ -f /run/secrets/build_ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/build_ca; fi; \
    npm ci && npm run build

FROM docker:29-cli AS docker-cli

FROM python:3.14-alpine
WORKDIR /app
COPY requirements.txt ./
RUN --mount=type=secret,id=build_ca \
    if [ -f /run/secrets/build_ca ]; then export PIP_CERT=/run/secrets/build_ca SSL_CERT_FILE=/run/secrets/build_ca; fi; \
    apk add --no-cache openssh-client-default git && pip install --no-cache-dir -r requirements.txt
COPY --from=docker-cli /usr/local/bin/docker /usr/local/bin/docker
COPY --from=docker-cli /usr/local/libexec/docker/cli-plugins/docker-compose /usr/local/libexec/docker/cli-plugins/docker-compose
COPY --from=frontend /build/frontend/dist ./frontend/dist
COPY backend ./backend
COPY configurations ./configurations
COPY CONFIG_SKILL.md ./CONFIG_SKILL.md
COPY docs/*.md ./docs/
ENV HOST=0.0.0.0 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
EXPOSE 8080 8443
CMD ["python", "-m", "backend.server"]
