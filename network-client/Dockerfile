FROM network-base

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        firefox-esr \
        filezilla \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/* /var/cache/apt/archives/*

COPY policies.json /usr/lib/firefox-esr/distribution/policies.json
