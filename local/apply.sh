#!/bin/sh
# Apply infra/lakehouse to the local AWS simulator. The state lives in a Docker volume.
set -eu
rm -f /work/*.tf
cp -r /src/. /work
cp /local/backend_override.tf /work
terraform init -input=false -no-color >/tmp/init.log || { cat /tmp/init.log; exit 1; }
case "${1:-apply}" in
  apply) terraform apply -auto-approve -input=false -no-color -var-file=envs/local.tfvars ;;
  check)
    # The simulator drops bucket tags at creation, and the second apply restores them.
    # After that, a plan must be empty: a setting that never settles is a bug.
    terraform apply -auto-approve -input=false -no-color -var-file=envs/local.tfvars
    terraform plan -detailed-exitcode -input=false -no-color -var-file=envs/local.tfvars ;;
esac
