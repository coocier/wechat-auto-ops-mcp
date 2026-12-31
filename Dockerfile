FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    WECHAT_OPS_HOME=/data \
    MCP_HOST=0.0.0.0 \
    MCP_PORT=18787

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir .

VOLUME ["/data"]
EXPOSE 18787

CMD ["wechat-ops", "serve", "--host", "0.0.0.0", "--port", "18787"]
