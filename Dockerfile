FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY web ./web
RUN useradd -m demo && mkdir /data && chown demo /data
ENV TRAININGPLAN_DB=/data/runs.sqlite3
USER demo
EXPOSE 8000
# Still bound to local use by the Host/Origin guard. Publish only to 127.0.0.1.
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
