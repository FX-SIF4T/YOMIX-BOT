FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends bash ca-certificates git \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 10001 --create-home yomix

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

COPY yomix-bot.py /app/yomix-bot.py
COPY .github/scripts/open-data-branch.sh .github/scripts/build_extension_market.py .github/scripts/extension_vetting.py /app/.github/scripts/
COPY .github/extensions/sources.json .github/extensions/compat.json /app/.github/extensions/
COPY .github/extensions/licenses/ /app/.github/extensions/licenses/

USER 10001:10001
EXPOSE 10000
CMD ["python3", "/app/yomix-bot.py"]
