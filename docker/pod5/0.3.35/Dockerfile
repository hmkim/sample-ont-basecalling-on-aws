# Original tag: amazonlinux:2023.8.20250715.0
FROM amazonlinux@sha256:472957840eacc161151bea727e9b7db4ca0c4fc857e870a9218e97f5c46b34e6

ARG POD5_VERSION='0.3.35'

RUN yum install -y python3-pip awscli procps shadow-utils && yum clean all
RUN pip install --no-cache-dir pod5==${POD5_VERSION}

# Create non-root user with home directory
RUN groupadd -r pod5user && useradd -r -g pod5user -m -d /home/pod5user pod5user

# Create a working directory that the user can write to
RUN mkdir -p /work && \
    chown -R pod5user:pod5user /work
WORKDIR /work

USER pod5user

# Add health check
HEALTHCHECK --interval=120s --timeout=60s --start-period=30s --retries=3 \
    CMD ["pod5", "--help"]
