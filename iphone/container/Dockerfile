FROM node:22-bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-venv ffmpeg ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && python3 -m venv /opt/video-button
ENV PATH="/opt/video-button/bin:$PATH" PYTHONUNBUFFERED=1
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt
COPY engine.py server.py /app/
RUN useradd --system --create-home downloader && chown -R downloader:downloader /app
USER downloader
WORKDIR /app
EXPOSE 8080
CMD ["python", "server.py"]
