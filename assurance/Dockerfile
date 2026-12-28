ARG BASE_IMAGE=python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7
FROM ${BASE_IMAGE}
ENV PYRIGHT_PYTHON_CACHE_DIR=/opt/pyright-cache
WORKDIR /opt/verifier
RUN apt-get update && apt-get install -y --no-install-recommends git libatomic1 && rm -rf /var/lib/apt/lists/*
COPY resources/verification-requirements.txt resources/verification-requirements.txt
RUN python -m pip install --no-cache-dir -r resources/verification-requirements.txt
COPY pyproject.toml README.md LICENSE MANIFEST.in ./
COPY src ./src
RUN python -m pip install --no-deps --no-build-isolation . && python -m pip check \
    && PYRIGHT_PYTHON_NODE_VERSION=26.15.1 pyright --version \
    && chmod -R a+rX /opt/pyright-cache \
    && ln -s /opt/pyright-cache/pyright-python/nodeenv/bin/node /usr/local/bin/node
WORKDIR /tmp
USER 65532:65532
ENTRYPOINT ["xp-qa"]
