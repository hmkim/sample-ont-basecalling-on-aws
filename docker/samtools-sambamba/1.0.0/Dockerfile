FROM ubuntu:24.04

ARG SAMTOOLS_VERSION='1.21'
ARG SAMBAMBA_VERSION='1.0.1'

RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install --no-install-recommends -y \
        wget \
        curl \
        unzip \
        procps \
        ca-certificates \
        samtools && \
    curl "https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip" -o "awscliv2.zip" && \
    unzip awscliv2.zip && \
    ./aws/install && \
    rm -rf awscliv2.zip aws/ && \
    apt-get clean && \
    rm -rf /var/lib/apt/lists/*

RUN wget -q https://github.com/biod/sambamba/releases/download/v${SAMBAMBA_VERSION}/sambamba-${SAMBAMBA_VERSION}-linux-amd64-static.gz && \
    gunzip sambamba-${SAMBAMBA_VERSION}-linux-amd64-static.gz && \
    mv sambamba-${SAMBAMBA_VERSION}-linux-amd64-static /usr/local/bin/sambamba && \
    chmod +x /usr/local/bin/sambamba

RUN groupadd -r mergeuser && \
    useradd -r -g mergeuser mergeuser

RUN mkdir -p /work && \
    chown -R mergeuser:mergeuser /work
WORKDIR /work

USER mergeuser

HEALTHCHECK --interval=120s --timeout=60s --start-period=30s --retries=3 \
    CMD ["samtools", "--version"]
