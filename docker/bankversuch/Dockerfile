# Versuch: Kontoumsätze mit AqBanking (freie Software, FinTS/HBCI) abholen – getrennt von bintafeln.
# Nur zum Ausprobieren, ob der Abruf mit der eigenen Bank ohne Bildschirm klappt. Anleitung: LIESMICH.md
FROM debian:trixie-slim
RUN apt-get update \
    && apt-get install -y --no-install-recommends aqbanking-tools ca-certificates python3 \
    && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home versuch
COPY versuch.sh adresse.py /usr/local/bin/
RUN chmod 755 /usr/local/bin/versuch.sh /usr/local/bin/adresse.py
USER versuch
WORKDIR /home/versuch
ENTRYPOINT ["/usr/local/bin/versuch.sh"]
