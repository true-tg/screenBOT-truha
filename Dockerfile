FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV DEBIAN_FRONTEND=noninteractive

WORKDIR /app

# Встановлюємо системні бібліотеки та шрифт Noto Color Emoji для кольорових емодзі
RUN apt-get update && apt-get install -y --no-install-recommends \
    fonts-noto-color-emoji \
    fonts-dejavu-core \
    wget \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Встановлюємо Python-залежності
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Встановлюємо браузер Chromium та його залежності для Playwright
RUN playwright install chromium && playwright install-deps chromium

# Копіюємо код проєкту
COPY . .

CMD ["python", "bot.py"]
