FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Not the slim image: rasterio needs libexpat, which slim leaves out
FROM python:3.13
WORKDIR /srv
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ ./
COPY --from=web /web/dist ./web
RUN useradd --uid 1000 kshetra && mkdir -p /data/media && chown -R kshetra /data
USER kshetra
ENV FRONTEND_DIST=/srv/web MEDIA_DIR=/data/media PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
