# A tiny stand-in "PBX" for trying DialDeck without a real phone system.
FROM alpine:3.24.4
RUN apk add --no-cache asterisk && rm -rf /etc/asterisk/*
COPY *.conf /etc/asterisk/
CMD ["asterisk", "-f", "-n", "-U", "asterisk", "-G", "asterisk"]
