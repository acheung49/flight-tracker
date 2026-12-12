FROM python:3.12-slim
WORKDIR /app
COPY flight_tracker/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY flight_tracker/tracker ./tracker
ENV TRACKER_DB=/data/tracker.db PORT=8000
EXPOSE 8000
CMD ["sh", "-c", "mkdir -p /data && uvicorn tracker.app:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
