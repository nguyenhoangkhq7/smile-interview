FROM python:3.12-slim-trixie AS base

RUN apt-get update \
    && apt-get install -y --no-install-recommends --only-upgrade \
        libssl3t64 libzstd1 openssl openssl-provider-legacy \
    && apt-get install -y --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system sandbox \
    && useradd --system --gid sandbox --no-create-home sandbox

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

USER sandbox
EXPOSE 8090

CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8090", "--workers", "1"]

FROM base AS compiled

USER root
RUN apt-get update \
    && apt-get install -y --no-install-recommends default-jdk-headless g++ golang-go \
        libjackson2-databind-java nlohmann-json3-dev golang-github-google-uuid-dev \
    && rm -rf /var/lib/apt/lists/*

COPY go_cache_seed.go .
RUN GO111MODULE=off GOPATH=/usr/share/gocode GOCACHE=/opt/smile-go-cache CGO_ENABLED=0 \
    GOENV=off GOTOOLCHAIN=local GOPROXY=off GOSUMDB=off \
    go build -p=2 -o /tmp/smile-go-seed go_cache_seed.go \
    && rm /tmp/smile-go-seed \
    && chmod -R a+rX /opt/smile-go-cache

COPY cpp_prelude.hpp /opt/smile-cpp/prelude.hpp
RUN g++ -std=c++20 -O0 -x c++-header /opt/smile-cpp/prelude.hpp

COPY server.py sandbox_shims.py compiled.py compilation_cache.py execution_queue.py job_privileges.py isolated_execution.py job_worker.py ./
USER sandbox

FROM docker:29.10.1-cli AS docker-cli

FROM base AS controller
USER root
COPY --from=docker-cli /usr/local/bin/docker /usr/local/bin/docker
COPY server.py sandbox_shims.py compiled.py compilation_cache.py execution_queue.py job_privileges.py isolated_execution.py ./
COPY controller_entrypoint.sh ./
RUN mkdir /run/smile-sandbox
ENTRYPOINT ["sh", "/app/controller_entrypoint.sh"]
CMD []

FROM base AS standard
COPY server.py sandbox_shims.py compiled.py compilation_cache.py execution_queue.py job_privileges.py isolated_execution.py job_worker.py ./
