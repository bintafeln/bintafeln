# Versuch: Kontoumsätze mit AqBanking (freie Software, FinTS/HBCI) abholen – getrennt von bintafeln.
# Nur zum Ausprobieren, ob der Abruf mit der eigenen Bank ohne Bildschirm klappt. Anleitung: LIESMICH.md
FROM debian:trixie-slim
# AqBanking aus den Backports: Erst ab Version 6.8 kennt es das Umsatzformat (camt.052.001.08), das
# die Volks- und Raiffeisenbanken seit Ende 2025 als einziges anbieten.
RUN echo "deb http://deb.debian.org/debian trixie-backports main" \
        > /etc/apt/sources.list.d/backports.list \
    && apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates python3 \
    && apt-get install -y --no-install-recommends -t trixie-backports aqbanking-tools \
    && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home versuch
COPY versuch.sh adresse.py /usr/local/bin/
RUN chmod 755 /usr/local/bin/versuch.sh /usr/local/bin/adresse.py
USER versuch
WORKDIR /home/versuch
ENTRYPOINT ["/usr/local/bin/versuch.sh"]
