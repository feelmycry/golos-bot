FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Install Chromium browser for Playwright (enables news parsing from alfabank.ru)
# libatomic1 нужна встроенному в Playwright Node.js
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 && playwright install chromium --with-deps

COPY . .

CMD ["python", "bot.py"]
