FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends python3 git ca-certificates procps && rm -rf /var/lib/apt/lists/*
COPY prospero-0.24.0-linux-x86_64.tar.gz /tmp/p.tgz
RUN echo "89ffa830d6a3fb7966ed9083ce7e9e25994b19c636eceaf5fd59d61edfe993a0  /tmp/p.tgz" | sha256sum -c - && tar -xzf /tmp/p.tgz -C /opt && ln -s /opt/prospero-0.24.0-linux-x86_64/prospero /usr/local/bin/prospero && rm /tmp/p.tgz
