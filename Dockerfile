# syntax=docker/dockerfile:1

# The ducta_server image: the web app, its API and the AI tools, plus Ducta (the engine
# and its CLI) underneath. Ducta is a separate repository, passed in as a named
# build context so neither repository copies the other:
#
#   docker build --build-context ducta=../ducta --target server -t ducta-server:latest .
#
# (docker compose does the same through `additional_contexts`.)

# Base image for the Python stages. Debian 13 underneath: JDK 21 (Spark 3.5 and 4).
ARG CONDA_IMAGE=anaconda/miniconda:26.9.4

# ==============================================================================
# Stage: ui-build — compile the React/Vite web app to static files. `npm run build`
# writes them into the Python package (src/ducta_server/server/ui_dist), which the wheel
# ships and the server serves: UI and API on one port. Node lives only here.
# ==============================================================================
FROM node:20-slim AS ui-build

WORKDIR /build/ui
COPY ui/package.json ui/package-lock.json ./
RUN npm ci
COPY ui/ ./
RUN npm run build

# ==============================================================================
# Stage: pybuild — conda and a compiler (arm64 sdists); never reaches an image.
# ==============================================================================
FROM ${CONDA_IMAGE} AS pybuild

ENV LANG=C.UTF-8 \
    LC_ALL=C.UTF-8 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update -qq && \
    apt-get install -y --no-install-recommends build-essential && \
    apt-get clean && rm -rf /var/lib/apt/lists/*

# ==============================================================================
# Stage: wheels — Ducta's wheel (from the `ducta` build context) and ducta_server's,
# with the web app inside.
# ==============================================================================
FROM pybuild AS wheels

RUN conda create -y -n build -c conda-forge --override-channels python=3.12 && conda clean -ya
ENV PATH=/opt/miniconda3/envs/build/bin:$PATH
RUN pip install build

WORKDIR /build
COPY --from=ducta pyproject.toml poetry.lock README.md LICENSE ./ducta/
COPY --from=ducta src ./ducta/src
COPY pyproject.toml README.md LICENSE NOTICE ./ducta_server/
COPY src ./ducta_server/src
COPY --from=ui-build /build/src/ducta_server/server/ui_dist ./ducta_server/src/ducta_server/server/ui_dist
RUN python -m build --wheel --outdir /dist ducta \
 && python -m build --wheel --outdir /dist ducta_server

# ==============================================================================
# Stage: env — the image's Python environment, built at the path it runs from
# (pip writes that absolute path into every command it installs).
# ==============================================================================
FROM pybuild AS env

RUN conda create -y -n ducta -c conda-forge --override-channels python=3.12 && conda clean -ya
ENV PATH=/opt/miniconda3/envs/ducta/bin:$PATH
COPY --from=wheels /dist /dist
RUN pip install --no-cache-dir --find-links /dist \
      "$(ls /dist/ducta-[0-9]*.whl)[spark,mlops]" "$(ls /dist/ducta_server-*.whl)"

# ==============================================================================
# Stage: base — the JRE and a non-root user. No build tools, no source, no Node.
# ==============================================================================
FROM ${CONDA_IMAGE} AS base

ENV LANG=C.UTF-8 \
    LC_ALL=C.UTF-8 \
    JAVA_HOME=/opt/java \
    PATH=/opt/miniconda3/envs/ducta/bin:$PATH \
    PYTHONUNBUFFERED=1

RUN apt-get update -qq && \
    apt-get install -y --no-install-recommends openjdk-21-jre-headless && \
    apt-get clean && \
    rm -rf /var/lib/apt/lists/* && \
    ln -sfn "$(dirname "$(dirname "$(readlink -f "$(command -v java)")")")" /opt/java && \
    "$JAVA_HOME/bin/java" -version

RUN useradd --create-home --uid 1000 --shell /bin/bash ducta
WORKDIR /ducta
RUN mkdir -p /ducta/data && chown -R ducta:ducta /ducta

# ==============================================================================
# Image: server — `ducta-server server start`: the web app and the API on one port.
# ==============================================================================
FROM base AS server

COPY --from=env /opt/miniconda3/envs/ducta /opt/miniconda3/envs/ducta
USER ducta
EXPOSE 8000 4040

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3).status == 200 else 1)"

# --no-browser: no browser in a container; --host 0.0.0.0 so the host can reach it
# (which then needs AUTH_ENABLED, or --allow-unauthenticated when intended).
ENTRYPOINT ["ducta-server", "server", "start"]
CMD ["--host", "0.0.0.0", "--port", "8000", "--no-browser"]

# ==============================================================================
# Stage: dev — a contributor environment: both checkouts installed editable,
# mounted by the compose dev override so the API reloads on save.
# ==============================================================================
FROM ${CONDA_IMAGE} AS dev

ENV LANG=C.UTF-8 \
    LC_ALL=C.UTF-8 \
    JAVA_HOME=/opt/java \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

RUN apt-get update -qq && \
    apt-get install -y --no-install-recommends \
        build-essential openjdk-21-jre-headless git && \
    apt-get clean && rm -rf /var/lib/apt/lists/* && \
    ln -sfn "$(dirname "$(dirname "$(readlink -f "$(command -v java)")")")" /opt/java

RUN conda create -y -n ducta -c conda-forge --override-channels python=3.12 && conda clean -ya
ENV PATH=/opt/miniconda3/envs/ducta/bin:$PATH

WORKDIR /workspace
COPY --from=ducta pyproject.toml poetry.lock README.md LICENSE ./ducta/
COPY --from=ducta src ./ducta/src
COPY pyproject.toml README.md LICENSE NOTICE ./ducta_server/
COPY src ./ducta_server/src
# Ducta first, editable: it satisfies ducta_server's pin.
RUN pip install --no-cache-dir -e "./ducta[spark,mlops]" \
 && pip install --no-cache-dir -e ./ducta_server pytest pytest-cov

WORKDIR /workspace/ducta_server
EXPOSE 8000 4040
CMD ["uvicorn", "ducta_server.server.main:app", "--host", "0.0.0.0", "--port", "8000", \
     "--reload", "--reload-dir", "/workspace/ducta_server/src", "--reload-dir", "/workspace/ducta/src"]
