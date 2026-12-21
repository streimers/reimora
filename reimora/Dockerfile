# Reimora — lokales HAOS-Add-on (aarch64 = Pi 4, amd64). Bewusst ohne BUILD_FROM/bashio.
FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /opt/reimora
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app app
COPY static static
COPY run.sh /run.sh
RUN chmod +x /run.sh

EXPOSE 9130
HEALTHCHECK --interval=60s --timeout=5s --start-period=20s \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:9130/api/health', timeout=4).status == 200 else 1)"
CMD ["/run.sh"]
