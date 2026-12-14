ARG PYTHON_IMAGE=python:3.14.4-slim-bookworm
FROM ${PYTHON_IMAGE}

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    HOME=/srv/huoyan/data/runtime PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /srv/huoyan

RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 tzdata \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt ./
RUN python -m pip install --no-cache-dir --only-binary=:all: -r requirements.txt

COPY app/ app/
COPY web/ web/
COPY scripts/build_assets.py scripts/sync_catalog.py scripts/
COPY deploy/ecs_config.py deploy/
RUN python scripts/build_assets.py \
    && install -m 0700 -d -o 10001 -g 10001 data/runtime \
    && install -m 0600 -o 10001 -g 10001 /dev/null data/runtime/.keep

USER 10001:10001
EXPOSE 8766
CMD ["python", "-m", "deploy.ecs_config"]
