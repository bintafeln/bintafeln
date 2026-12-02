# Dienst "bank" (ADR 0186): holt Kontoumsätze mit dem freien Programm AqBanking (FinTS/HBCI) bei
# der Bank ab. Läuft nur mit dem Compose-Profil "bank"; bintafeln selbst spricht nie mit der Bank.
FROM debian:trixie-slim

ENV PYTHONUNBUFFERED=1

# Mit jedem neuen Stand (./betrieb übergibt den Tag) holt der Bau die Pakete frisch – so kommt
# eine neue Version von AqBanking mit jedem Update, nicht erst mit einem neuen Grundabbild.
ARG STAND=
RUN echo "Stand: ${STAND}" > /etc/bank-stand

# AqBanking aus den Backports: Erst ab Version 6.8 kennt es das Umsatzformat (camt.052.001.08), das
# die Volks- und Raiffeisenbanken seit Ende 2025 als einziges anbieten.
RUN echo "deb http://deb.debian.org/debian trixie-backports main" \
        > /etc/apt/sources.list.d/backports.list \
    && apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates python3 tzdata \
    && apt-get install -y --no-install-recommends -t trixie-backports aqbanking-tools \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home bank \
    && mkdir /daten && chown bank:bank /daten && chmod 700 /daten

COPY bank.py /usr/local/bin/bank.py

USER bank
VOLUME /daten
EXPOSE 8701
CMD ["python3", "/usr/local/bin/bank.py"]
