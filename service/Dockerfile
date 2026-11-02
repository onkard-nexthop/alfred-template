# Alfred's website. It reads the repo, and writes only intents to the queue.
FROM python:3.12-slim

ARG DEBIAN_FRONTEND=noninteractive

# git, read-only: /history runs `git log` for the commit list.
RUN apt-get update \
 && apt-get install -y --no-install-recommends git \
 && rm -rf /var/lib/apt/lists/*

# compose runs this as the host's uid, which has no passwd entry here. HOME
# points somewhere writable on the tmpfs for anything that wants a dotfile.
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HOME=/tmp

WORKDIR /srv

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

EXPOSE 25373
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "25373", "--no-access-log"]
