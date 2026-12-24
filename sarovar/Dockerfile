# Inside an organisation, point these at its own registry and package mirror. apt uses the sources of the base image.
ARG BASE_IMAGE=python:3.12-slim
ARG PIP_INDEX_URL=https://pypi.org/simple
# Only for a mirror without HTTPS: its host name
ARG PIP_TRUSTED_HOST=

FROM ${BASE_IMAGE}
ARG PIP_INDEX_URL
ARG PIP_TRUSTED_HOST

# Apply OS security patches
RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/*

WORKDIR /app

ENV PIP_INDEX_URL=${PIP_INDEX_URL} \
    PIP_TRUSTED_HOST=${PIP_TRUSTED_HOST} \
    PIP_ROOT_USER_ACTION=ignore \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    SAROVAR_SSO_DEV_MODE=false

# Install dependencies first (layer caching)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy backend
COPY api/ ./api/
COPY run_server.py ./

# Install CycloneDX SBOM tool
RUN python3 -m pip install --no-cache-dir cyclonedx-bom

# Generate CycloneDX Software Bill of Materials (SBOM)
RUN python3 -m cyclonedx_py environment --of JSON -o /SCA-bom.json

# Copy frontend (static files)
COPY web/ ./web/

EXPOSE 9090

HEALTHCHECK --interval=30s --timeout=10s --retries=3 \
    CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:9090/api/health')" || exit 1

CMD ["python3", "run_server.py"]
