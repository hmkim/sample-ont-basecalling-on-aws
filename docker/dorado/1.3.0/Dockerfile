# Original tag: nvidia/cuda:13.1.0-runtime-ubuntu24.04
FROM nvidia/cuda@sha256:17b999b6882af79f41995f4807c32335734434d91ff0f6cdeaabc9115e7dab64

ARG DORADO_VERSION='1.3.0'

# install requirements
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install --no-install-recommends -y \
         wget \
         unzip \
         curl \
         procps && \
    apt-get clean && \
    rm -rf /var/lib/apt/lists/* && \
    curl "https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip" -o "awscliv2.zip" && \
    unzip awscliv2.zip && \
    ./aws/install


# get and install dorado
RUN wget https://cdn.oxfordnanoportal.com/software/analysis/dorado-${DORADO_VERSION}-linux-x64.tar.gz && \
    tar xzf dorado-${DORADO_VERSION}-linux-x64.tar.gz && \
    mv dorado-${DORADO_VERSION}-linux-x64 /usr/local/dorado && \
    ln -s /usr/local/dorado/bin/dorado /usr/local/bin/dorado && \
    rm dorado-${DORADO_VERSION}-linux-x64.tar.gz

# get and install dorado models
ENV DORADO_MODELS_DIRECTORY=/usr/local/dorado/models

RUN mkdir $DORADO_MODELS_DIRECTORY && \
    cd $DORADO_MODELS_DIRECTORY && \
    dorado download --model dna_r10.4.1_e8.2_400bps_fast@v5.2.0 && \
    dorado download --model dna_r10.4.1_e8.2_400bps_hac@v5.2.0 && \
    dorado download --model dna_r10.4.1_e8.2_400bps_sup@v5.2.0

# Create non-root user
RUN groupadd -r doradouser && \
    useradd -r -g doradouser doradouser

# Create a working directory that the user can write to
RUN mkdir -p /work && \
    chown -R doradouser:doradouser /work
WORKDIR /work

USER doradouser

# Add health check
HEALTHCHECK --interval=120s --timeout=60s --start-period=30s --retries=3 \
    CMD ["dorado", "--help"]
