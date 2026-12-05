FROM python:3.12-slim
WORKDIR /srv
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ .
# chain mode reads contracts/deployments/<chain>.json; mount or copy it to /contracts/deployments
ENV DEPLOYMENTS_FILE=
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
