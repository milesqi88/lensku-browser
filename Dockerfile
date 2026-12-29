# Lensku Browser — Runtime & Profile Manager Container (Linux x64 / WSL2)
#
# This image ships the cross-platform Python Profile Manager, local WebUI,
# built-in authenticated proxy relay, detection lab, and all Chromium Linux
# runtime shared libraries. Mount your compiled/unpacked Lensku Browser binary
# directory at /opt/lensku-browser (or build it on Linux via scripts/build.sh
# and package it with scripts/package-release.sh).
#
# Quick start:
#   docker compose up --build
#   # Open http://127.0.0.1:8760/ in your host browser

FROM python:3.12-slim-bookworm

# Optional APT mirror override (e.g. --build-arg APT_MIRROR=mirrors.ustc.edu.cn)
ARG APT_MIRROR=""

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    LENSKU_BROWSER_HOME=/data/lensku-home \
    LENSKU_BROWSER_BIN=/opt/lensku-browser/chrome

RUN if [ -n "$APT_MIRROR" ]; then \
      sed -i "s|deb.debian.org|$APT_MIRROR|g" /etc/apt/sources.list.d/debian.sources; \
    fi && \
    apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates \
      openssl \
      fonts-liberation \
      libasound2 \
      libatk-bridge2.0-0 \
      libatk1.0-0 \
      libcairo2 \
      libcups2 \
      libdbus-1-3 \
      libdrm2 \
      libexpat1 \
      libgbm1 \
      libglib2.0-0 \
      libnspr4 \
      libnss3 \
      libpango-1.0-0 \
      libx11-6 \
      libx11-xcb1 \
      libxcb1 \
      libxcomposite1 \
      libxdamage1 \
      libxext6 \
      libxfixes3 \
      libxkbcommon0 \
      libxrandr2 \
      libxshmfence1 \
      xdg-utils \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml LICENSE THIRD_PARTY_NOTICES.md README.md lensku_browser.py ./
COPY src/ ./src/
COPY tools/ ./tools/
COPY examples/ ./examples/

RUN pip install --no-cache-dir --no-build-isolation -e . || pip install --no-cache-dir -e .

RUN mkdir -p /data/lensku-home /opt/lensku-browser

ENTRYPOINT ["lensku-browser"]
CMD ["webui", "--port", "8760"]
