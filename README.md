# Vélib' Lakehouse on AWS, as Code

[![CI/CD](https://github.com/aminesk12/cloud-lakehouse-terraform/actions/workflows/ci.yml/badge.svg)](https://github.com/aminesk12/cloud-lakehouse-terraform/actions/workflows/ci.yml)

How often is a Paris bike station empty when you need it? This platform records the live state of about 1,400 Vélib' stations and answers per station and per hour. Everything, from the storage to the permissions, is defined in Terraform.

**Stack:** Terraform · AWS (S3, Glue, EMR Serverless, Athena, IAM) · Apache Iceberg · PySpark · Airflow · GitHub Actions

> **Status:** the infrastructure is applied to an AWS *simulator* ([moto](https://github.com/getmoto/moto)) on every CI run. It has not been deployed to a real AWS account.

```mermaid
flowchart LR
  F[Vélib' live feed] -->|every 15 min| B[(Bronze<br/>raw JSON)]
  B -->|hourly, Spark| A{{Audit branch<br/>quality checks}}
  A -->|pass| S[(Silver)]
  A -.->|fail| X[Kept aside,<br/>readers see nothing]
  S --> G[(Gold<br/>hourly metrics)]
  G --> Q[Athena, or any Iceberg engine]
```

## Run it for free

You only need Docker with about 5 GB of memory. No AWS account, no key.

```bash
docker compose up -d --build
docker compose run --rm lake -m lakehouse.demo
```

The first command starts the simulator, applies the Terraform to it and starts Airflow. The second runs the pipeline on synthetic data with known answers, including a bad hour that must be rejected.

Airflow (http://localhost:8090) then collects the real feed every 15 minutes. After the first full hour:

```bash
docker compose run --rm lake -m lakehouse.report
```

The simulator keeps its data in memory: stopping it erases the lake. Run `docker compose up -d` to recreate the infrastructure.

## Design decisions

**Bad data is never published.** Each hour is written to an Iceberg *branch* first. If more than half of the stations are missing, rows are duplicated or many counts are impossible, `main` does not move and readers keep the last good version. The rejected rows stay on the branch to investigate.

**Every job can run twice.** Landing replaces the rows of its own run, and Spark merges on natural keys. A retry or a late re-run gives the same tables.

**One code base, two targets.** The only difference between the laptop and AWS is where a job is submitted (`lakehouse/submit.py`) and one endpoint variable. The local Spark and Iceberg versions are those of EMR 7.14.

**Nothing runs between jobs.** EMR Serverless stops after 5 idle minutes and has a hard vCPU limit, jobs are killed after 30 minutes, Athena refuses to scan more than 1 GB per query, and a budget alert is available.

**Spark only where it helps.** Landing two small files uses PyIceberg and takes seconds. Both engines write the same tables.

**Airflow is not in the Terraform.** A managed Airflow environment (MWAA) is billed around the clock, which would cost far more than the jobs. It runs in Docker here, and Terraform produces the exact policy its identity needs.

## Security

- GitHub deploys with short-lived OIDC credentials. No AWS key is stored.
- The dev and prod deploy roles are separate, and prod waits for a reviewer.
- Buckets are private and encrypted, and refuse unencrypted connections.
- The Spark role reaches only its own databases and buckets. `terraform test` fails if a wildcard permission or a public bucket appears.

## CI

| Job | Proves |
|---|---|
| `code` | Transformations, quality rules, idempotent landing, EMR submission |
| `terraform` | Format, validity, security and cost rules, Trivy scan |
| `lakehouse` | Terraform applies and is stable, the quality gate works, Airflow runs the real jobs |

## Deploy to a real AWS account

This can cost money. Set a budget first.

1. With administrator credentials: `terraform -chdir=infra/bootstrap init`, then `apply`. It creates the state bucket and the deploy roles.
2. In GitHub, create the environments `dev` and `prod`, and add yourself as required reviewer on `prod`. In each, set the variable `DEPLOY_ROLE_ARN` from the bootstrap output.
3. Set the repository variables `STATE_BUCKET` and `AWS_DEPLOY_ENABLED=true`. The next push to `main` deploys.
4. Give Airflow the values of `terraform output airflow_environment` plus `CODE_VERSION`, and remove `AWS_ENDPOINT_URL`.

`terraform destroy` removes a dev environment completely. Production buckets refuse to be deleted while they hold data.

## Known limits

- The simulator checks that resources and API calls are accepted. It does not enforce IAM permissions and does not run Spark on EMR, so a first real deployment may need adjustments.
- Emptiness is measured from a snapshot every 15 minutes. Shorter shortages are missed.

## Data

[Vélib' Métropole open data](https://www.velib-metropole.fr/donnees-open-data-gbfs-du-service-velib-metropole), Licence Ouverte / Open Licence (Etalab).
