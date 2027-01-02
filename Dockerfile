# syntax=docker/dockerfile:1

FROM python:3.12-alpine AS builder

WORKDIR /build
COPY src/matdecl /install/site-packages/matdecl

RUN python3 -m compileall -q /install/site-packages/matdecl \
    && mkdir -p /install/bin \
    && printf '#!/usr/local/bin/python3\nimport sys\nfrom matdecl.cli import main\nif __name__ == "__main__":\n    raise SystemExit(main())\n' > /install/bin/matdecl \
    && cp /install/bin/matdecl /install/bin/matdecl-xml \
    && chmod 0755 /install/bin/matdecl /install/bin/matdecl-xml


FROM python:3.12-alpine

ARG IMAGE_VERSION="0.2.1"
ARG IMAGE_REVISION=""

LABEL org.opencontainers.image.title="matdecl-xml" \
      org.opencontainers.image.description="Zero-dependency, XXE-safe IPC-1752A/B & IEC 62474 Material Declaration XML parser with EU RoHS 3 (2027 Cliff Radar), ECHA REACH SVHC, and EU PFAS/POPs screening." \
      org.opencontainers.image.url="https://bomxml.cuhuuhoang.com" \
      org.opencontainers.image.documentation="https://github.com/everlasting-data-labs/matdecl-xml#readme" \
      org.opencontainers.image.source="https://github.com/everlasting-data-labs/matdecl-xml" \
      org.opencontainers.image.vendor="Everlasting Data Labs" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.version="${IMAGE_VERSION}" \
      org.opencontainers.image.revision="${IMAGE_REVISION}"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONNOUSERSITE=1

COPY --from=builder --chown=0:0 /install/site-packages/matdecl /usr/local/lib/python3.12/site-packages/matdecl
COPY --from=builder --chown=0:0 /install/bin/matdecl /usr/local/bin/matdecl
COPY --from=builder --chown=0:0 /install/bin/matdecl-xml /usr/local/bin/matdecl-xml

# Strip package managers and caches for minimal, air-gap-hardened runtime surface
RUN rm -rf \
      /usr/local/lib/python3.12/site-packages/pip* \
      /usr/local/lib/python3.12/site-packages/wheel* \
      /usr/local/lib/python3.12/site-packages/setuptools* \
      /usr/local/lib/python3.12/ensurepip \
      /usr/local/bin/pip* \
      /usr/local/bin/wheel* \
      /root/.cache \
      /tmp/* \
    && mkdir -p /work \
    && chmod 0755 /work

WORKDIR /work

USER 65534:65534

ENTRYPOINT ["matdecl"]
CMD ["--help"]
