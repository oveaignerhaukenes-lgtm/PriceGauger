FROM python:3.12-slim
WORKDIR /app
COPY crypto_arbitrage_lab_v1.py crypto_arbitrage_lab_worker_v1.py ./
CMD ["python", "-B", "crypto_arbitrage_lab_worker_v1.py"]
