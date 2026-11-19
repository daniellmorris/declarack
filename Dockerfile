FROM node:24-alpine AS frontend
WORKDIR /build
COPY package.json package-lock.json ./
RUN --mount=type=secret,id=build_ca \
    if [ -f /run/secrets/build_ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/build_ca; fi; npm ci
COPY index.html ./
COPY src ./src
RUN npm run build

FROM docker:29-cli AS docker-cli

FROM python:3.14-alpine
WORKDIR /app
COPY requirements.txt ./
RUN --mount=type=secret,id=build_ca \
    if [ -f /run/secrets/build_ca ]; then export PIP_CERT=/run/secrets/build_ca SSL_CERT_FILE=/run/secrets/build_ca; fi; \
    apk add --no-cache openssh-client-default && pip install --no-cache-dir -r requirements.txt
COPY --from=docker-cli /usr/local/bin/docker /usr/local/bin/docker
COPY --from=frontend /build/dist ./dist
COPY server.py node_agent.py dashboard_core.py adapters_support.py configuration_store.py ssh_transport.py ./
COPY adapters ./adapters
ENV HOST=0.0.0.0 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
EXPOSE 8080
CMD ["python", "server.py"]
