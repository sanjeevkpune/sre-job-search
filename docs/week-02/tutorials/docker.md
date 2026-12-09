# Tutorial: Docker and container images

## 1. What a container really is

A container is a normal Linux process with:
- **namespaces** (its own view of PIDs, network, mounts, hostname, users),
- **cgroups** (limits on CPU, memory, IO: this is what Kubernetes `resources.limits` sets),
- a **root filesystem** from an image.

No hypervisor, no separate kernel. That is why containers start in milliseconds, and why a kernel exploit can escape one. Run as non-root and drop capabilities.

## 2. Images and layers

An image is a stack of read-only layers plus metadata (entrypoint, env, user). Each `RUN`, `COPY` and `ADD` adds a layer. Docker caches layers: if a layer's inputs have not changed, it is reused.

**Order instructions from least to most frequently changing:**

```dockerfile
COPY requirements.txt .          # changes rarely → cached
RUN pip install -r requirements.txt
COPY app ./app                   # changes every commit → only this layer rebuilds
```

## 3. Our Dockerfile explained (`apps/Dockerfile`)

| Line | Why |
|---|---|
| `ARG PYTHON_VERSION=3.12` / `FROM python:...-slim` | slim base: smaller, fewer CVEs than the full image |
| `AS build` / `AS runtime` | **multi-stage**: compilers and pip caches stay in the build stage; runtime gets only `/venv` and the code |
| `ARG SERVICE` | one Dockerfile builds all three services |
| `python -m venv /venv` | a self-contained dependency folder that is easy to copy between stages |
| `useradd --uid 10001` + `USER 10001` | not root. Kubernetes `runAsNonRoot` and `runAsUser: 10001` enforce it |
| `PYTHONUNBUFFERED=1` | logs appear immediately (no buffering), essential for `kubectl logs` |
| `CMD ["sh","-c","exec uvicorn ..."]` | `exec` replaces the shell, so uvicorn is PID 1 and receives SIGTERM for a graceful shutdown |
| `--timeout-graceful-shutdown 20` | finish in-flight requests; less than `terminationGracePeriodSeconds: 30` |

`.dockerignore` keeps tests, caches and local databases out of the build context.

## 4. Tags and registries

- **Tag with the git SHA**, not `latest`. Then a tag always means one exact build, rollbacks are exact, and Kubernetes actually pulls a new image (a reused `latest` tag with `IfNotPresent` silently runs the old one).
- **Immutable tags in ECR** (`image_tag_mutability = "IMMUTABLE"`) make overwriting a tag impossible.
- **Digests** (`image@sha256:...`) are the strongest pin.
- ECR **scan on push** finds known CVEs in OS packages; Amazon Inspector adds continuous scanning.
- ECR **lifecycle policy** expires old images (storage costs money).

## 5. Commands for daily support work

```bash
docker build -f apps/Dockerfile --build-arg SERVICE=orders -t sre-shop/orders:dev apps
docker run --rm -it -p 8002:8080 -e CATALOG_URL=http://host.docker.internal:8001 sre-shop/orders:dev
docker ps --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'
docker logs -f <container>
docker exec -it <container> sh
docker inspect <container> --format '{{.State.ExitCode}} {{.State.OOMKilled}}'
docker stats --no-stream
docker image history sre-shop/orders:dev
docker system df && docker system prune      # disk usage / cleanup

# ECR
aws ecr get-login-password | docker login --username AWS --password-stdin <acct>.dkr.ecr.ap-south-1.amazonaws.com
aws ecr describe-image-scan-findings --repository-name sre-shop/orders --image-id imageTag=<sha>
```

## 6. Docker Compose

`deploy/compose/docker-compose.yml` runs Postgres + 3 services on one network. Service names are DNS names (`http://catalog:8080`). Key ideas:

- `depends_on: { condition: service_healthy }` waits for the health check, not just container start.
- Named volume `pgdata` keeps data across restarts; `docker compose down -v` deletes it.
- YAML anchors (`x-service: &service`) remove repetition.

Compose is for local work. Kubernetes adds scheduling across nodes, self-healing, rolling updates and service discovery at scale.

## 7. Security checklist for images

- [ ] Slim or distroless base, pinned version
- [ ] Multi-stage build, no compilers in runtime
- [ ] Non-root user, read-only root filesystem in Kubernetes (`/tmp` as emptyDir)
- [ ] No secrets in the image (`docker history` shows build args and ENV)
- [ ] Scan in CI and in the registry; rebuild regularly for base-image patches
- [ ] Health endpoints for probes

## 8. Common problems

| Symptom | Cause | Fix |
|---|---|---|
| `exec format error` | image built for arm64 (Apple Silicon) runs on amd64 nodes | `docker buildx build --platform linux/amd64` (or multi-arch) |
| Container exits immediately, no logs | CMD wrong, or app crashes before logging | `docker run -it --entrypoint sh <image>` and start it by hand |
| Slow builds | cache busted by copying code before installing deps | reorder layers |
| Logs only appear at exit | Python buffering | `PYTHONUNBUFFERED=1` |
| Graceful shutdown ignored, exit 137 after 30 s | shell is PID 1 and swallows SIGTERM | `exec` form |
