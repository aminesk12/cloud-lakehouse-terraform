FROM apache/airflow:3.4.1-python3.11
USER root
RUN apt-get update && apt-get install -y --no-install-recommends default-jre-headless procps \
    && rm -rf /var/lib/apt/lists/* && mkdir -p /opt/lake && chown airflow:0 /opt/lake
USER airflow
WORKDIR /opt/lake
COPY --chown=airflow:0 requirements.txt ./
# Separate virtualenv: Spark and Airflow need different library versions
RUN python -m venv .venv && .venv/bin/pip install --no-cache-dir -r requirements.txt
# The Iceberg version that EMR 7.14 ships
ARG ICEBERG=1.10.1
RUN cd .venv/lib/python3.11/site-packages/pyspark/jars \
    && for a in iceberg-spark-runtime-3.5_2.12 iceberg-aws-bundle; do \
         curl -fsSLO --retry 3 https://repo1.maven.org/maven2/org/apache/iceberg/$a/$ICEBERG/$a-$ICEBERG.jar; done
COPY --chown=airflow:0 lakehouse lakehouse
COPY --chown=airflow:0 airflow/dags /opt/airflow/dags
