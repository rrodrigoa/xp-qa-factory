ARG BASE_IMAGE
FROM ${BASE_IMAGE}
ENV PYRIGHT_PYTHON_CACHE_DIR=/opt/pyright-cache
WORKDIR /opt/verifier
COPY . /opt/verifier
RUN python -m pip install --no-cache-dir -r resources/verification-requirements.txt && python -m pip install --no-deps --no-build-isolation . && python -m pip check && pyright --version && chmod -R a+rX /opt/pyright-cache
WORKDIR /tmp
USER 65532:65532
ENTRYPOINT ["xp-qa"]
