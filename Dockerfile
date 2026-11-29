FROM python:3.11-slim

# qpdf (pdf repair/unlock helper), ghostscript (compression), poppler (pdf->png),
# p7zip (7z/rar extraction), libreoffice (document conversion), fonts.
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        qpdf \
        ghostscript \
        poppler-utils \
        p7zip-full \
        unrar-free \
        libreoffice-writer \
        libreoffice-calc \
        libreoffice-impress \
        fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Persist the Pyrogram session file across restarts
RUN mkdir -p /app/data
ENV PYTHONUNBUFFERED=1

CMD ["python", "bot.py"]
