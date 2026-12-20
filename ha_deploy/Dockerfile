FROM python:3.12-alpine
RUN apk add --no-cache ca-certificates rclone && mkdir -p /data
WORKDIR /app
ENV PYTHONUNBUFFERED=1
COPY index.html app.js dashboard.js panels.js core.js drive.js server.py storage.py packages.py reviews.py operations.py jobs.py /app/
RUN python -B -c "import server, sqlite3, zlib" && rclone version
EXPOSE 8099
CMD ["python", "-B", "server.py"]
