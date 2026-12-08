FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends ghostscript \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 10001 invoice

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY extract_invoice.py invoice_fields.py invoice_report.py web_app.py ./
COPY web/index.html web/demo.js web/
COPY samples/demo-invoice.pdf samples/unseen-layout.pdf samples/

ENV PYTHONDONTWRITEBYTECODE=1
USER invoice
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn web_app:app --host 0.0.0.0 --port ${PORT:-8000}"]
