# Helm Values for abcd MLOps Forms

Values files for deploying with [abcd-shared-chartslib](https://bitbucket.org/abcddevelopment/abcd-shared-chartslib).

## Charts Used

| Service | Chart | Values File |
|---------|-------|-------------|
| API | abcd-base-api | api/d-abcdau-values.yaml |
| UI | abcd-base-api | ui/d-abcdau-values.yaml |
| Worker | abcd-message-worker | worker/d-abcdau-values.yaml |

## Prerequisites

1. Clone abcd-shared-chartslib:
   ```bash
   git clone git@bitbucket.org:abcddevelopment/abcd-shared-chartslib.git
   ```

2. KEDA installed (for worker scaling)

3. ClusterTriggerAuthentication `keda-trigger-auth-aws-credentials-irsa` (KEDA operator needs IRSA to read SQS metrics)

4. Kong Gateway with `kong-shared-platform` HTTPRoute parent (or disable httpRoute and use Ingress)

## Deploy

```bash
# From project root
CHARTLIB=../abcd-shared-chartslib
NS=mlops-forms

# Create namespace
kubectl create namespace $NS

# API
helm upgrade --install mlops-forms-api $CHARTLIB/charts/abcd-base-api \
  -f k8s_values/api/d-abcdau-values.yaml -n $NS

# UI
helm upgrade --install mlops-forms-ui $CHARTLIB/charts/abcd-base-api \
  -f k8s_values/ui/d-abcdau-values.yaml -n $NS

# Worker (uses scaledDeployment - long-running pods)
helm upgrade --install mlops-forms-worker $CHARTLIB/charts/abcd-message-worker \
  -f k8s_values/worker/d-abcdau-values.yaml -n $NS
```

## Worker Modes

The abcd-message-worker chart supports:

- **scaledDeployment** (default in our values): Long-running pods that poll SQS. Matches our `sqs_worker.py` infinite loop design. Scale 0–N based on queue length.
- **scaledJob**: One KEDA Job per message. Requires worker to process one message and exit. Would need worker changes to support this mode.
