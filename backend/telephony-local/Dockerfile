FROM python:3.12-slim

WORKDIR /srv

RUN pip install --no-cache-dir "numpy>=1.26,<3"

COPY app/telephony /srv/app/telephony

ENV PYTHONPATH=/srv \
    PYTHONUNBUFFERED=1

CMD ["python", "-m", "app.telephony.run"]
