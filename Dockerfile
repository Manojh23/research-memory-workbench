FROM node:22-slim AS web
WORKDIR /web
COPY web/package*.json ./
RUN npm ci
COPY web .
RUN npm run build
FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml .
COPY memory_workbench memory_workbench
RUN pip install --no-cache-dir . && useradd -m researcher && mkdir .data && chown researcher .data
COPY --from=web /web/dist web/dist
USER researcher
EXPOSE 8767
CMD ["python", "-m", "memory_workbench.cli", "serve"]
