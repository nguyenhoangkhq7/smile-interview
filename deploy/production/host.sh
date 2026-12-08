#!/usr/bin/env bash
# Invoked as root through SSM in a private, per-transaction release directory.
set -euo pipefail
umask 077
cd "$(dirname "$0")/../.."
source /etc/smile/production.conf
export AWS_DEFAULT_REGION AWS_PAGER=""
export BACKEND_IMAGE AI_IMAGE CODE_RUNNER_IMAGE CODE_RUNNER_CONTROLLER_IMAGE GNN_CHECKPOINT_DIR RDS_CA_BUNDLE
export APP_CORS_ALLOWED_ORIGINS RDS_ENDPOINT RDS_DB_NAME
BACKEND_IMAGE=$(jq -er .backend manifest.json)
AI_IMAGE=$(jq -er .ai manifest.json)
CODE_RUNNER_IMAGE=$(jq -er .code_runner manifest.json)
CODE_RUNNER_CONTROLLER_IMAGE=$(jq -er .code_runner_controller manifest.json)
checkpoint_file="$PWD/deploy/gnn-v5.sha256"
read -r checksum filename < "$checkpoint_file"
[[ $checksum == "$(jq -er .checkpoint manifest.json)" ]]
[[ $API_HOST =~ ^[a-z0-9.-]+$ && $APP_CORS_ALLOWED_ORIGINS =~ ^https://[A-Za-z0-9.-]+$ ]]
GNN_CHECKPOINT_DIR="/var/lib/smile/models/$checksum"
RDS_CA_BUNDLE=/etc/smile/rds-global-bundle.pem
compose=(docker compose -p smile-production -f deploy/docker-compose.staging.yml -f deploy/production/compose.yml)

case "${1:?prepare or activate}" in
prepare)
    echo 'Prepare: checking certificates, configuration, and the model checkpoint'
    [[ -s $RDS_CA_BUNDLE && -s /etc/letsencrypt/live/$API_HOST/fullchain.pem ]]
    [[ -s /etc/letsencrypt/live/$API_HOST/privkey.pem ]]
    mkdir -p backend ai-service "$GNN_CHECKPOINT_DIR"
    for service in backend ai-service; do
        aws ssm get-parameter --with-decryption --name "/smile/production/$service" \
            --query Parameter.Value --output text > "$service/.env"
    done
    # Only accept the team's pinned model before touching live containers.
    if [[ ! -f $GNN_CHECKPOINT_DIR/$filename ]]; then
        aws s3 cp --no-progress "s3://$RELEASE_BUCKET/models/$checksum/$filename" "$GNN_CHECKPOINT_DIR/download"
        (cd "$GNN_CHECKPOINT_DIR"; echo "$checksum  download" | sha256sum -c -)
        chmod 644 "$GNN_CHECKPOINT_DIR/download"
        mv "$GNN_CHECKPOINT_DIR/download" "$GNN_CHECKPOINT_DIR/$filename"
    fi
    (cd "$GNN_CHECKPOINT_DIR"; sha256sum -c "$checkpoint_file")
    chmod 755 "$GNN_CHECKPOINT_DIR"
    sed -i "s/api-staging\.example\.com/$API_HOST/g" deploy/nginx/staging.conf
    chmod 644 deploy/nginx/staging.conf
    registry=${BACKEND_IMAGE%%/*}
    echo 'Prepare: pulling release images'
    aws ecr get-login-password | docker login --username AWS --password-stdin "$registry"
    "${compose[@]}" config --quiet
    # Avoid downloading and unpacking multiple service images on the host at once.
    "${compose[@]}" --parallel 1 pull --quiet
    docker pull --quiet "$CODE_RUNNER_IMAGE"
    echo 'Prepare: checking AI routing and GNN inference'
    "${compose[@]}" run --rm --no-deps -T --entrypoint python ai-service -m app.provider_routing
    "${compose[@]}" run --rm --no-deps -T --entrypoint python ai-service - < deploy/production/smoke-gnn.py
    echo 'Prepare: checking the code runner and backend configuration'
    "${compose[@]}" run --rm --no-deps -T --entrypoint python code-runner -c \
        'from server import ExecuteRequest, _execute; result = _execute(ExecuteRequest(language="python", code="print(7)")); assert result.stdout.strip() == "7", result.compile_error'
    "${compose[@]}" run --rm --no-deps --entrypoint sh backend -ec 'test -n "$JWT_SECRET" && test -n "$SPRING_DATASOURCE_USERNAME" && test -n "$SPRING_DATASOURCE_PASSWORD"'
    echo 'Prepare: warming the SBERT cache'
    "${compose[@]}" run --rm --no-deps -T ai-service python -c \
        'from matching_cv.app.core.config import settings; from matching_cv.app.core.model_loader import model_loader; model_loader.load_model(settings.STAGE3_MODEL_NAME, revision=settings.STAGE3_MODEL_REVISION)'
    # Check TLS files/config even on the first release, before backend DNS exists.
    "${compose[@]}" run --rm --no-deps --entrypoint sh nginx -ec 'echo "127.0.0.1 backend" >> /etc/hosts; nginx -t'
    ;;
activate)
    "${compose[@]}" up -d --no-build --wait --wait-timeout 420
    "${compose[@]}" exec -T ai-service python -m app.provider_routing
    "${compose[@]}" exec -T nginx nginx -s reload
    "${compose[@]}" exec -T ai-service python - <<'PY'
import os

import httpx
from app.ai_runtime import TOKEN_HEADER, key_bytes, machine_token

if not os.environ.get("AI_RUNTIME_BACKEND_URL", "").strip():
    raise RuntimeError("AI runtime backend URL is missing")

response = httpx.get(
    "http://127.0.0.1:8000/internal/runtime/status",
    headers={TOKEN_HEADER: machine_token(key_bytes())},
    timeout=10,
    trust_env=False,
)
response.raise_for_status()
print("AI runtime configuration check passed")
PY
    "${compose[@]}" exec -T ai-service python - < deploy/production/smoke-gnn.py
    "${compose[@]}" exec -T ai-service sh -ec 'python - --socket "$CODE_RUNNER_SOCKET"' < scripts/check-local-isolated-sandbox.py
    curl -fsS --retry 5 --retry-all-errors "https://$API_HOST/actuator/health" | jq -e '.status == "UP"'
    ;;
*) exit 2 ;;
esac
