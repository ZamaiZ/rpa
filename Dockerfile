# Robô Mega RPA para VPS Linux: Chromium visível sob Xvfb, noVNC para o CAPTCHA e o painel web.
# A versão da imagem acompanha o Playwright fixado em requirements.txt.
FROM mcr.microsoft.com/playwright/python:v1.65.2-noble

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUTF8=1 \
    LANG=C.UTF-8 \
    PYTHONUNBUFFERED=1 \
    PATH=/opt/venv/bin:$PATH \
    PYTHONPATH=/app/src \
    DISPLAY=:99 \
    MEGA_RPA_CONTAINER=1 \
    MEGA_RPA_VIEWPORT=1360x768 \
    MEGA_RPA_HOST=0.0.0.0 \
    MEGA_RPA_NOVNC=127.0.0.1:6080 \
    MEGA_RPA_NOVNC_DIR=/usr/share/novnc \
    MEGA_RPA_PROFILE_DIR=/data/profile \
    XDG_DATA_HOME=/data/xdg

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        python3-venv xvfb openbox x11vnc novnc websockify supervisor tini \
        fonts-liberation fonts-dejavu-core fonts-noto-color-emoji \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt ./
RUN python3 -m venv /opt/venv \
    && pip install --no-cache-dir -r requirements.txt

COPY src ./src
COPY config.docker.json ./config.docker.json
COPY docker ./docker
RUN chmod +x docker/entrypoint.sh \
    && mkdir -p /data \
    && chown -R pwuser:pwuser /data /app

# O trabalho acontece em /data: configuração, .env opcional, .local (ledger, sessões, coordenadas).
VOLUME /data
WORKDIR /data
USER pwuser
EXPOSE 8765

HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8765/healthz', timeout=4)"

ENTRYPOINT ["/usr/bin/tini", "--", "/app/docker/entrypoint.sh"]
CMD ["supervisord", "-n", "-c", "/app/docker/supervisord.conf"]
