# Poker GTO Trainer - web server with TexasSolver live solving.
#
#   docker build -t poker-trainer:latest .
#
# Stage 1 builds TexasSolver (AGPL-3.0, https://github.com/bupticybee/TexasSolver,
# console branch) from a local copy of its source, passed in as the extra build
# context "texassolver" (see deploy/docker-compose.yml). Stage 2 is the Python
# web server.
#
# Without compose:
#   docker build --build-context texassolver=../TexasSolver -t poker-trainer:latest .

FROM python:3.11-slim-bookworm AS solver
RUN apt-get update \
 && apt-get install -y --no-install-recommends cmake build-essential \
 && rm -rf /var/lib/apt/lists/*
COPY --from=texassolver . /opt/TexasSolver
# Start from a clean build folder (the copy may hold a build from another machine)
RUN rm -rf /opt/TexasSolver/build /opt/TexasSolver/install /opt/TexasSolver/.git \
 && test -f /opt/TexasSolver/CMakeLists.txt && test -d /opt/TexasSolver/resources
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
