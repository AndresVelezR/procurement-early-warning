#!/usr/bin/env bash
# Paso 14 de infraestructura: ORQUESTACIÓN de la capa por lotes con AWS Step Functions.
# Dónde corre: tu portátil (control remoto). Crea todo en Do the Thing (<AWS_ACCOUNT_ID>), us-east-2.
#
# Antes: trusted y refined se lanzaban a mano, uno tras otro, con 05_correr_spark.sh, y el catálogo y el
# reentrenamiento eran otros comandos. Ahora una máquina de estados ("senal-pipeline-lotes") los encadena:
#
#   VerificarIngesta (los 3 _SUCCESS de raw) → Trusted (Spark) → Refined (Spark) → Catálogo (2 rastreadores en paralelo)
#   → ¿reentrenar? → enciende senal-app → entrena por SSM → espera el resultado
#
# Cada paso espera al anterior (.sync), reintenta errores temporales de AWS y, si algo falla, se detiene con un error
# con nombre (IngestaIncompleta, FalloSpark, FalloCatalogo, FalloEntrenamiento). El historial de cada corrida (qué
# paso, cuánto tardó, con qué datos) queda en la consola de Step Functions.
#
# Por qué Step Functions y no Airflow (MWAA): MWAA cobra un ambiente encendido (~US$ 0,49/h, > US$ 350/mes) para un
# flujo que corre pocas veces al mes; Step Functions cobra por transición (≈ US$ 0,001 por corrida) y ya integra
# EMR Serverless, Glue, EC2 y SSM sin código intermedio.
#
# Quién la dispara: (a) la ingesta, al terminar con todos los conteos cuadrados (ingesta/user_data.sh), o (b) a mano:
#   ./infra/14_orquestacion.sh --correr 2026-11-16 [--reentrenar] [--ejecutores N]
set -euo pipefail
cd "$(dirname "$0")/.."
export AWS_PROFILE=senal AWS_REGION=us-east-2
CUENTA="$(aws sts get-caller-identity --query Account --output text)"
[ "$CUENTA" = "${AWS_ACCOUNT_ID:?export AWS_ACCOUNT_ID first}" ] || { echo "Cuenta equivocada: $CUENTA" >&2; exit 1; }
BUCKET="senal-temprana-${CUENTA}"
NOMBRE="senal-pipeline-lotes"
ROL="senal-sfn-pipeline"
SM_ARN="arn:aws:states:${AWS_REGION}:${CUENTA}:stateMachine:${NOMBRE}"

correr () {   # fecha [--reentrenar] [--ejecutores N]
  local fecha="$1" reentrenar=false ejecutores=10; shift
  local APP; APP="$(aws emr-serverless list-applications --query "applications[?name=='senal-spark'].id | [0]" --output text)"
  while [ $# -gt 0 ]; do case "$1" in --reentrenar) reentrenar=true;; --ejecutores) ejecutores="$2"; shift;; esac; shift; done
  local eje
  eje="$(aws stepfunctions start-execution --state-machine-arn "$SM_ARN" --name "corte-${fecha}-$(date +%H%M%S)" \
        --input "{\"fecha_corte\": \"${fecha}\", \"reentrenar\": ${reentrenar}, \"max_ejecutores\": ${ejecutores}}" \
        --query executionArn --output text)"
  echo "Corrida iniciada: $eje"
  while :; do
    local estado; estado="$(aws stepfunctions describe-execution --execution-arn "$eje" --query status --output text)"
    echo "$(date +%T) $estado"
    [ "$estado" = "RUNNING" ] || break; sleep 60
  done
  aws stepfunctions describe-execution --execution-arn "$eje" --query '{estado:status,inicio:startDate,fin:stopDate,error:error,causa:cause}'
  # Tiempos y consumo: se piden a EMR por el ID de cada trabajo (EMR publica el consumo unos segundos después de
  # terminar, por eso la máquina de estados guarda solo el ID y no lo lee al instante).
  local salida; salida="$(aws stepfunctions describe-execution --execution-arn "$eje" --query output --output text)"
  for paso in trusted refined; do
    local id; id="$(printf '%s' "$salida" | python3 -c "import json,sys; s=sys.stdin.read().strip(); print(((json.loads(s) if s and s!='None' else {}).get('$paso') or {}).get('id',''))")"
    [ -n "$id" ] && aws emr-serverless get-job-run --application-id "$APP" --job-run-id "$id" \
      --query "jobRun.[totalExecutionDurationSeconds, totalResourceUtilization.vCPUHour, totalResourceUtilization.memoryGBHour]" \
      --output text | awk -v p="$paso" '{print p": "$1" s · "$2" vCPU-h · "$3" GB-h"}'
  done
  [ "$(aws stepfunctions describe-execution --execution-arn "$eje" --query status --output text)" = "SUCCEEDED" ]
}
if [ "${1:-}" = "--correr" ]; then shift; correr "$@"; exit $?; fi

# 1. El código que corre es el del repositorio (Spark lo lee de artifacts/).
for s in trusted refined; do aws s3 cp "spark/${s}.py" "s3://${BUCKET}/artifacts/spark/${s}.py" --quiet; done

# 2. Rol de la máquina de estados: solo lo que cada paso necesita.
APP="$(aws emr-serverless list-applications --query "applications[?name=='senal-spark'].id | [0]" --output text)"
ROL_EMR="$(aws iam get-role --role-name senal-emr-job --query Role.Arn --output text)"
if ! aws iam get-role --role-name "$ROL" >/dev/null 2>&1; then
  aws iam create-role --role-name "$ROL" --tags Key=proyecto,Value=senal-temprana --assume-role-policy-document '{
    "Version": "2012-10-17",
    "Statement": [{"Effect": "Allow", "Principal": {"Service": "states.amazonaws.com"}, "Action": "sts:AssumeRole"}]}' >/dev/null
  sleep 10
fi
aws iam put-role-policy --role-name "$ROL" --policy-name pipeline-lotes --policy-document "{
  \"Version\": \"2012-10-17\",
  \"Statement\": [
    {\"Sid\": \"VerificarIngesta\", \"Effect\": \"Allow\", \"Action\": \"s3:GetObject\",
     \"Resource\": \"arn:aws:s3:::${BUCKET}/raw/*/_SUCCESS\"},
    {\"Sid\": \"ListarRaw\", \"Effect\": \"Allow\", \"Action\": \"s3:ListBucket\", \"Resource\": \"arn:aws:s3:::${BUCKET}\",
     \"Condition\": {\"StringLike\": {\"s3:prefix\": \"raw/*\"}}},
    {\"Sid\": \"Spark\", \"Effect\": \"Allow\", \"Action\": [\"emr-serverless:StartJobRun\", \"emr-serverless:GetJobRun\", \"emr-serverless:CancelJobRun\"],
     \"Resource\": [\"arn:aws:emr-serverless:${AWS_REGION}:${CUENTA}:/applications/${APP}\",
                    \"arn:aws:emr-serverless:${AWS_REGION}:${CUENTA}:/applications/${APP}/jobruns/*\"]},
    {\"Sid\": \"PasarRolSpark\", \"Effect\": \"Allow\", \"Action\": \"iam:PassRole\", \"Resource\": \"${ROL_EMR}\",
     \"Condition\": {\"StringEquals\": {\"iam:PassedToService\": \"emr-serverless.amazonaws.com\"}}},
    {\"Sid\": \"EsperarSpark\", \"Effect\": \"Allow\", \"Action\": [\"events:PutTargets\", \"events:PutRule\", \"events:DescribeRule\"],
     \"Resource\": \"arn:aws:events:${AWS_REGION}:${CUENTA}:rule/StepFunctionsGetEventsForEMRServerlessJobRule\"},
    {\"Sid\": \"Catalogo\", \"Effect\": \"Allow\", \"Action\": [\"glue:StartCrawler\", \"glue:GetCrawler\"],
     \"Resource\": [\"arn:aws:glue:${AWS_REGION}:${CUENTA}:crawler/senal-trusted\", \"arn:aws:glue:${AWS_REGION}:${CUENTA}:crawler/senal-refined\"]},
    {\"Sid\": \"VerServidor\", \"Effect\": \"Allow\", \"Action\": [\"ec2:DescribeInstances\", \"ec2:DescribeInstanceStatus\"], \"Resource\": \"*\"},
    {\"Sid\": \"EncenderServidor\", \"Effect\": \"Allow\", \"Action\": \"ec2:StartInstances\",
     \"Resource\": \"arn:aws:ec2:${AWS_REGION}:${CUENTA}:instance/*\", \"Condition\": {\"StringEquals\": {\"aws:ResourceTag/Name\": \"senal-app\"}}},
    {\"Sid\": \"OrdenarEntrenar\", \"Effect\": \"Allow\", \"Action\": \"ssm:SendCommand\",
     \"Resource\": \"arn:aws:ssm:${AWS_REGION}::document/AWS-RunShellScript\"},
    {\"Sid\": \"OrdenarEntrenarSoloSenalApp\", \"Effect\": \"Allow\", \"Action\": \"ssm:SendCommand\",
     \"Resource\": \"arn:aws:ec2:${AWS_REGION}:${CUENTA}:instance/*\", \"Condition\": {\"StringEquals\": {\"ssm:resourceTag/Name\": \"senal-app\"}}},
    {\"Sid\": \"VerEntrenamiento\", \"Effect\": \"Allow\", \"Action\": \"ssm:GetCommandInvocation\", \"Resource\": \"*\"}
  ]}"

# 3. La máquina de estados (definición legible en infra/orquestacion/pipeline_lotes.asl.json).
DEF="$(sed -e "s|__BUCKET__|${BUCKET}|g" -e "s|__APP__|${APP}|g" -e "s|__ROL_EMR__|${ROL_EMR}|g" infra/orquestacion/pipeline_lotes.asl.json)"
aws stepfunctions validate-state-machine-definition --definition "$DEF" --query '{resultado:result,problemas:diagnostics}'
ROL_ARN="$(aws iam get-role --role-name "$ROL" --query Role.Arn --output text)"
if aws stepfunctions describe-state-machine --state-machine-arn "$SM_ARN" >/dev/null 2>&1; then
  aws stepfunctions update-state-machine --state-machine-arn "$SM_ARN" --definition "$DEF" --role-arn "$ROL_ARN" >/dev/null
else
  aws stepfunctions create-state-machine --name "$NOMBRE" --definition "$DEF" --role-arn "$ROL_ARN" \
    --tags key=proyecto,value=senal-temprana >/dev/null
fi

# 4. La ingesta puede dispararla al terminar (solo esta máquina de estados, nada más).
aws iam put-role-policy --role-name senal-ingesta-ec2 --policy-name disparar-pipeline --policy-document "{
  \"Version\": \"2012-10-17\",
  \"Statement\": [{\"Effect\": \"Allow\", \"Action\": \"states:StartExecution\", \"Resource\": \"${SM_ARN}\"}]}"
echo "Listo: ${SM_ARN}"
echo "Correr: ./infra/14_orquestacion.sh --correr 2026-11-16 [--reentrenar] [--ejecutores N]"
