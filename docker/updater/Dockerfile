# Dienst "updater" (ADR 0043): führt Updates aus, die in bintafeln angefordert werden.
# Docker-CLI mit Compose und git; bash für ./betrieb.
FROM docker:28-cli

# tzdata: die Notfall-Kopie liest zur eingestellten Ortszeit ein (ADR 0270)
RUN apk add --no-cache bash tzdata

COPY updater.sh /usr/local/bin/updater
RUN chmod 755 /usr/local/bin/updater

ENTRYPOINT ["updater"]
CMD ["dienst"]
