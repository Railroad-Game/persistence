FROM ghcr.io/astral-sh/uv:python3.11-alpine

ARG GITLAB_TOKEN=""
ARG PROJECT_ID="53053"

ENV PYTHONDONTWRITEBYTECODE=1 \
  PYTHONUNBUFFERED=1 \
  GITLAB_TOKEN=${GITLAB_TOKEN} \
  PROJECT_ID=${PROJECT_ID}

WORKDIR /app

RUN apk add --no-cache git build-base linux-headers && \
  git config --global url."https://gitlab-ci-token:${GITLAB_TOKEN}@gitlab-etu.fil.univ-lille.fr".insteadOf "https://gitlab-etu.fil.univ-lille.fr"

COPY . .

RUN uv sync --index "https://gitlab-ci-token:${GITLAB_TOKEN}@gitlab-etu.fil.univ-lille.fr/api/v4/projects/${PROJECT_ID}/packages/pypi/simple"
RUN uv add uvloop

CMD ["uv", "run", "python", "main.py"]
