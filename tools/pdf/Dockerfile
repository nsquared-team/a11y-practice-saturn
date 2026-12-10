# Everything the PDF build needs, kept off the host machine.
FROM python:3.12-slim-bookworm

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fontconfig poppler-utils curl ca-certificates \
 && rm -rf /var/lib/apt/lists/*

# The site's two typefaces (SIL Open Font License), as static files at a pinned version.
RUN mkdir -p /usr/share/fonts/truetype/halo && cd /usr/share/fonts/truetype/halo \
 && base=https://cdn.jsdelivr.net/fontsource/fonts \
 && for s in 400-normal 500-normal 600-normal 400-italic 500-italic; do \
      curl -fsSL -o "cormorant-garamond-$s.ttf" "$base/cormorant-garamond@5.3.1/latin-$s.ttf"; done \
 && for s in 300-normal 400-normal 500-normal 600-normal; do \
      curl -fsSL -o "hanken-grotesk-$s.ttf" "$base/hanken-grotesk@5.3.1/latin-$s.ttf"; done \
 && fc-cache -f

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
