FROM python:3.13-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

RUN adduser --disabled-password --no-create-home appuser

COPY . .

RUN mkdir -p /app/data && chown appuser:appuser /app/data

USER appuser

ENV MPLCONFIGDIR=/tmp/matplotlib

CMD ["python", "bot.py"]
