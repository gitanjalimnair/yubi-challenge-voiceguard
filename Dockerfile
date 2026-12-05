# Exact image digest (not a moving tag) for reproducible builds.
# Resolved from python:3.13-slim with: docker inspect --format="{{index .RepoDigests 0}}" python:3.13-slim
FROM python@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app
COPY requirements.txt .
# --no-deps: install exactly the pinned set, nothing resolved at build time
RUN pip install --no-deps --default-timeout=120 --retries 10 -r requirements.txt && pip check

COPY src ./src
COPY tests ./tests
COPY data ./data
COPY scripts ./scripts
COPY pytest.ini .

# Fail the build if any invariant test fails.
RUN python -m pytest

# End-to-end demo on sample data (< 10 s). Results go to /app/reports.
CMD ["python", "-m", "voiceguard.cli", "demo", "--data-dir", "data", "--out-dir", "reports"]