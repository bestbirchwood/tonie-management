FROM python:3.12-slim
LABEL org.opencontainers.image.source="https://github.com/bestbirchwood/tonie-management" \
      org.opencontainers.image.description="Bespielt Kreativ-Tonies abends automatisch mit der nächsten Hörspielfolge" \
      org.opencontainers.image.licenses="MIT"
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app/tonie_management.py app/podcasts.py ./
ENV PYTHONUNBUFFERED=1
EXPOSE 8095
HEALTHCHECK --interval=60s --timeout=5s --start-period=20s --retries=3 \
  CMD python3 -c "import urllib.request,os;urllib.request.urlopen('http://127.0.0.1:%s/' % os.environ.get('PORT','8095'),timeout=4)" || exit 1
CMD ["python3", "tonie_management.py"]
