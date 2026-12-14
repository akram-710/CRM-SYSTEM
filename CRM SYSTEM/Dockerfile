FROM python:3.13-slim
WORKDIR /app
COPY server.py index.html app.js style.css ./
ENV CRM_HOST=0.0.0.0 CRM_PORT=8000
EXPOSE 8000
CMD ["python", "server.py"]
