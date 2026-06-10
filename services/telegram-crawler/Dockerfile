# Skyfall-CTI · GitHub CTI Dataset Fetcher
# Productor programatico: descarga datasets CTI desde GitHub
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
CMD ["python", "main.py"]
