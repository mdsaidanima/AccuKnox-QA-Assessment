# Wisecow Container Image
# Uses Debian Bookworm Slim for a small footprint with official apt packages
# for fortune-mod, cowsay, and OpenBSD netcat (required for the -N flag).
FROM debian:bookworm-slim

# Metadata labels (OCI standard)
LABEL org.opencontainers.image.title="wisecow" \
      org.opencontainers.image.description="Containerized Wisecow (cowsay + fortune) HTTP server" \
      org.opencontainers.image.source="https://github.com/nyrahul/wisecow" \
      org.opencontainers.image.licenses="Apache-2.0"

# Avoid interactive prompts during apt package installation
ENV DEBIAN_FRONTEND=noninteractive

# Install runtime dependencies only, then clean apt caches to minimize image size:
# - fortune-mod: provides the `fortune` binary
# - fortunes-min: provides quote data files (required with --no-install-recommends)
# - cowsay: provides the `cowsay` binary
# - netcat-openbsd: provides `nc` supporting the `-lN` flags used in wisecow.sh
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        fortune-mod \
        fortunes-min \
        cowsay \
        netcat-openbsd && \
    apt-get clean && \
    rm -rf /var/lib/apt/lists/*

# Debian installs `fortune` and `cowsay` into /usr/games, which is not in the
# default non-login shell PATH inside slim container images.
ENV PATH="/usr/games:${PATH}"

# Create a dedicated non-root user and group (UID/GID 10001)
RUN groupadd --gid 10001 wisecow && \
    useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin wisecow

WORKDIR /app

# Copy the original application script and license
COPY wisecow.sh LICENSE /app/

# Normalize line endings defensively (in case built from a Windows checkout),
# make the script executable, and grant ownership of /app to the non-root user
# so wisecow.sh can create its named pipe (FIFO) named `response`.
RUN sed -i 's/\r$//' /app/wisecow.sh && \
    chmod 755 /app/wisecow.sh && \
    chown -R wisecow:wisecow /app

# Run as non-root user for container security best practices
USER wisecow

# Wisecow listens on TCP port 4499 (defined as SRVPORT=4499 in wisecow.sh)
EXPOSE 4499

# Lightweight TCP readiness/health check (no curl/wget needed in slim image)
HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
    CMD nc -z -w 2 127.0.0.1 4499 || exit 1

CMD ["/app/wisecow.sh"]
