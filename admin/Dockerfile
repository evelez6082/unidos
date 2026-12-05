FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY admin/ /app/admin/
COPY portal/ /app/portal-src/
COPY docker/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh && useradd -r -u 10001 acopio && mkdir /portal && chown acopio /portal
USER acopio
ENV PORTAL_DIR=/portal ACOPIO_HOST=0.0.0.0 ACOPIO_PORT=8080
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8080/health')"
ENTRYPOINT ["/entrypoint.sh"]
CMD ["python", "/app/admin/server.py"]
