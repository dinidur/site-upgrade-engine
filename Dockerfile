FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
COPY config ./config

RUN pip install --no-cache-dir .

# Point at a mounted ruleset with:
#   docker run -v $PWD/config:/rules -e SITE_UPGRADE_RULESET=/rules/operator_beta.yaml ...
ENV SITE_UPGRADE_RULESET=/app/config/operator_default.yaml

RUN useradd --create-home app && chown -R app /app
USER app

ENTRYPOINT ["site-upgrade"]
CMD ["-"]
