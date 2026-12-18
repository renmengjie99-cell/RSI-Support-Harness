FROM python:3.11-slim
WORKDIR /app
COPY . /app
RUN pip install --no-cache-dir -e ".[dev,evals]"
EXPOSE 8000
CMD ["uvicorn", "rsi_support_harness.interfaces.api:app", "--host", "0.0.0.0", "--port", "8000"]
