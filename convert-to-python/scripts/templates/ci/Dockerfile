# Builds and tests the converted project from a clean checkout.
FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml .
COPY src ./src
COPY tests ./tests
RUN pip install --no-cache-dir ".[test]" && (python -m pytest -q; rc=$?; [ $rc -eq 0 ] || [ $rc -eq 5 ])
CMD ["python", "-m", "pytest", "-q"]
