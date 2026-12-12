# Built on the Pi by Home Assistant. Debian-based Python so wheels exist for
# 64-bit and 32-bit Raspberry Pi (no compiling on the device).
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY tracker ./tracker
ENV PYTHONUNBUFFERED=1
# Settings come from /data/options.json (the app's Configuration tab); data lives in /data.
CMD ["uvicorn", "tracker.app:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips=*"]
