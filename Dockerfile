# Poker GTO Trainer - web server with TexasSolver live solving.
#
#   docker build -t poker-trainer:latest .
#
# Stage 1 builds TexasSolver (AGPL-3.0, https://github.com/bupticybee/TexasSolver,
# console branch). Stage 2 is the Python web server.

FROM python:3.11-slim-bookworm AS solver
RUN apt-get update \
 && apt-get install -y --no-install-recommends git cmake build-essential ca-certificates \
 && rm -rf /var/lib/apt/lists/*
ARG TEXAS_SOLVER_REF=console
RUN git clone --depth 1 --branch ${TEXAS_SOLVER_REF} https://github.com/bupticybee/TexasSolver.git /opt/TexasSolver
WORKDIR /opt/TexasSolver/build
RUN cmake .. -DCMAKE_BUILD_TYPE=Release && make -j"$(nproc)" \
 && test -x /opt/TexasSolver/build/console_solver
# Keep only what the solver needs at run time: the binary and ./resources
RUN mkdir -p /out/build \
 && cp /opt/TexasSolver/build/console_solver /out/build/ \
 && cp -r /opt/TexasSolver/resources /out/resources \
 && (cp /opt/TexasSolver/LICENSE /out/LICENSE || true)


FROM python:3.11-slim-bookworm
RUN apt-get update \
 && apt-get install -y --no-install-recommends libgomp1 \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --create-home --uid 1000 poker
COPY --from=solver /out /opt/TexasSolver

WORKDIR /app
COPY requirements-web.txt ./
RUN pip install --no-cache-dir -r requirements-web.txt "treys>=0.1.8"
COPY . .

ENV PYTHONUNBUFFERED=1 \
    DATA_DIR=/data/web \
    TEXAS_SOLVER_DIR=/opt/TexasSolver \
    LIVE_SOLVES=1
RUN mkdir -p /data/web && chown -R poker:poker /data /app
USER poker
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz')" || exit 1
CMD ["uvicorn", "web.server:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
