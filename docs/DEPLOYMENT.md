# Deployment Guide

This guide covers deploying the Code Review Agent to production environments.

## Prerequisites

- Docker and Docker Compose
- A server with at least 2GB RAM
- Domain name with SSL certificate (for webhooks)
- GitHub App configured
- OpenAI API access

## Environment Setup

### 1. Create Production Environment File

```bash
# Create production .env file
cp .env.example .env.production
```

Edit `.env.production`:

```bash
# Application
APP_ENV=production
APP_DEBUG=false
LOG_LEVEL=INFO

# GitHub App Authentication
GITHUB_APP_ID=your-app-id
GITHUB_PRIVATE_KEY_PATH=/secrets/github-private-key.pem
GITHUB_WEBHOOK_SECRET=your-secure-webhook-secret

# OpenAI
OPENAI_API_KEY=sk-your-production-key
OPENAI_MODEL=gpt-4o

# Redis
REDIS_URL=redis://redis:6379/0

# Observability
OTEL_ENDPOINT=http://jaeger:4317
ENABLE_TRACING=true
```

### 2. Secrets Management

Store sensitive files securely:

```bash
# Create secrets directory
mkdir -p secrets

# Copy GitHub private key
cp /path/to/github-private-key.pem secrets/

# Set permissions
chmod 600 secrets/github-private-key.pem
```

## Docker Deployment

### Build and Deploy

```bash
# Build images
docker-compose -f docker-compose.yml build

# Start all services
docker-compose -f docker-compose.yml up -d

# Check status
docker-compose ps

# View logs
docker-compose logs -f api
```

### Service Ports

| Service | Port | Description |
|---------|------|-------------|
| API | 8000 | FastAPI application |
| Redis | 6379 | Task queue (internal) |
| Jaeger UI | 16686 | Tracing dashboard |
| Flower | 5555 | Celery monitoring |

## Kubernetes Deployment

### Prerequisites

- Kubernetes cluster (1.25+)
- kubectl configured
- Helm 3.x (optional)

### Kubernetes Manifests

Create `k8s/` directory with the following files:

**namespace.yaml:**
```yaml
apiVersion: v1
kind: Namespace
metadata:
  name: code-review-agent
```

**configmap.yaml:**
```yaml
apiVersion: v1
kind: ConfigMap
metadata:
  name: code-review-agent-config
  namespace: code-review-agent
data:
  APP_ENV: "production"
  OPENAI_MODEL: "gpt-4o"
  LOG_LEVEL: "INFO"
  ENABLE_TRACING: "true"
```

**secret.yaml:**
```yaml
apiVersion: v1
kind: Secret
metadata:
  name: code-review-agent-secrets
  namespace: code-review-agent
type: Opaque
stringData:
  OPENAI_API_KEY: "sk-your-key"
  GITHUB_WEBHOOK_SECRET: "your-secret"
  GITHUB_PRIVATE_KEY: |
    -----BEGIN RSA PRIVATE KEY-----
    ...
    -----END RSA PRIVATE KEY-----
```

**deployment.yaml:**
```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: code-review-agent-api
  namespace: code-review-agent
spec:
  replicas: 2
  selector:
    matchLabels:
      app: code-review-agent-api
  template:
    metadata:
      labels:
        app: code-review-agent-api
    spec:
      containers:
      - name: api
        image: code-review-agent:latest
        ports:
        - containerPort: 8000
        envFrom:
        - configMapRef:
            name: code-review-agent-config
        - secretRef:
            name: code-review-agent-secrets
        resources:
          requests:
            memory: "512Mi"
            cpu: "250m"
          limits:
            memory: "1Gi"
            cpu: "1000m"
        livenessProbe:
          httpGet:
            path: /health/live
            port: 8000
          initialDelaySeconds: 10
          periodSeconds: 30
        readinessProbe:
          httpGet:
            path: /health/ready
            port: 8000
          initialDelaySeconds: 5
          periodSeconds: 10
```

**service.yaml:**
```yaml
apiVersion: v1
kind: Service
metadata:
  name: code-review-agent-api
  namespace: code-review-agent
spec:
  selector:
    app: code-review-agent-api
  ports:
  - port: 80
    targetPort: 8000
  type: ClusterIP
```

### Deploy to Kubernetes

```bash
# Create namespace and apply manifests
kubectl apply -f k8s/namespace.yaml
kubectl apply -f k8s/configmap.yaml
kubectl apply -f k8s/secret.yaml
kubectl apply -f k8s/deployment.yaml
kubectl apply -f k8s/service.yaml

# Check deployment
kubectl get pods -n code-review-agent
```

## Reverse Proxy Setup (Nginx)

```nginx
upstream code_review_agent {
    server localhost:8000;
}

server {
    listen 443 ssl http2;
    server_name review.yourdomain.com;

    ssl_certificate /etc/letsencrypt/live/review.yourdomain.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/review.yourdomain.com/privkey.pem;

    location / {
        proxy_pass http://code_review_agent;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    # Webhook endpoint with increased timeout
    location /webhooks/ {
        proxy_pass http://code_review_agent;
        proxy_read_timeout 120s;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }
}
```

## Monitoring

### Health Checks

- **Liveness**: `GET /health/live` - Basic health check
- **Readiness**: `GET /health/ready` - Full dependency check

### Metrics Endpoints

Configure Prometheus scraping:

```yaml
scrape_configs:
  - job_name: 'code-review-agent'
    static_configs:
      - targets: ['localhost:8000']
```

### Logging

Logs are output as JSON for easy parsing:

```json
{
  "timestamp": "2024-01-15T10:30:00.000Z",
  "level": "info",
  "event": "review_completed",
  "repo": "owner/repo",
  "pr_number": 123,
  "findings": 5,
  "duration_ms": 15234
}
```

## Scaling Considerations

### API Servers

- Stateless, can be horizontally scaled
- Recommended: 2+ replicas for high availability
- Memory: 512MB-1GB per instance

### Celery Workers

- Scale based on review volume
- Recommended: 2-4 workers per instance
- Configure concurrency based on CPU cores

### Redis

- Single instance sufficient for most deployments
- Consider Redis Cluster for high volume
- Enable persistence for job durability

## Troubleshooting

### Common Issues

**Webhook not receiving events:**
1. Verify webhook URL is accessible from GitHub
2. Check webhook secret matches
3. Review GitHub webhook delivery logs

**Reviews timing out:**
1. Increase `task_time_limit` in Celery config
2. Check OpenAI API rate limits
3. Reduce `MAX_FILES_PER_PR` for large PRs

**Memory issues:**
1. Increase container memory limits
2. Reduce worker concurrency
3. Check for memory leaks in logs

### Debug Mode

Enable debug mode for troubleshooting:

```bash
APP_DEBUG=true
LOG_LEVEL=DEBUG
```

⚠️ **Warning**: Never enable debug mode in production with real data.
