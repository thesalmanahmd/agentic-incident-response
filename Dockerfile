FROM python:3.13-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY incident_response incident_response
RUN pip install --no-cache-dir ".[studio]" && useradd --create-home studio && mkdir /data && chown studio /data
USER studio
ENV STUDIO_BIND=0.0.0.0 INCIDENT_STATE=/data/state.json FASTEMBED_CACHE_PATH=/data/models
EXPOSE 8321
CMD ["incident", "studio"]
