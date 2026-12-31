FROM python:3.12-slim-trixie
RUN apt-get update && apt-get install -y --no-install-recommends fonts-noto-cjk gmediarender gstreamer1.0-plugins-good gstreamer1.0-libav gstreamer1.0-plugins-base && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir aioesphomeapi==46.34.0 aiohttp==3.14.5 pillow==13.0.0
WORKDIR /opt
COPY display.py bridge.py index.html ./ariya/
CMD ["python","-u","-m","ariya.bridge"]
