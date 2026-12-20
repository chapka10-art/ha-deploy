FROM python:3.12-alpine
WORKDIR /app
COPY index.html app.js core.js drive.js /app/
USER 65534:65534
EXPOSE 8099
CMD ["python", "-m", "http.server", "8099", "--bind", "0.0.0.0", "--directory", "/app"]
