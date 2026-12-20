FROM python:3.12-alpine
RUN apk add --no-cache ca-certificates rclone
WORKDIR /app
COPY index.html app.js dashboard.js panels.js core.js drive.js server.py storage.py packages.py reviews.py operations.py jobs.py /app/
EXPOSE 8099
CMD ["python", "-B", "server.py"]
