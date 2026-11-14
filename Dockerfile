# Dockerfile for event-orgunit-custom-code OpenHIM mediator
# Build: docker build -t event-orgunit-custom-code .
# Run: docker run --env-file .env event-orgunit-custom-code

FROM python:3.11-slim

# Set working directory
WORKDIR /app

# Install system dependencies (minimal)
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Create non-root user
RUN groupadd -r appuser && useradd -r -g appuser appuser

# Copy requirements first for better caching
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY core/ ./core/
COPY adapters/ ./adapters/
COPY event-orgunit-custom-code.py .
COPY openfn-event-orgunit-custom-code.py .
COPY test_script.py .

# Change ownership to non-root user
RUN chown -R appuser:appuser /app

# Switch to non-root user
USER appuser

# Default environment variables (can be overridden by .env or docker-compose)
ENV DHIS2_BASE_URL=https://165.211.23.6:5000/dhis2-api
ENV ATTRIBUTE_CODE=code_bunec
ENV EVENTS_QUERY_PARAMS=program=xxx&orgUnit=yyy&fields=event,orgUnit,program,programStage,dataValues,status
ENV MAPPING_CSV_PATH=
ENV MAPPING_CSV_DELIMITER=,
ENV MAPPING_CSV_UID_COL=orgUnit_uid
ENV MAPPING_CSV_CODE_COL=custom_code

# Entrypoint
ENTRYPOINT ["python3", "event-orgunit-custom-code.py"]