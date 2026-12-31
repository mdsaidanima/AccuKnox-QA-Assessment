# Interview Preparation Notes

Simple, clear explanations of every component in this project so you can confidently explain **what** you built, **why** you made specific engineering decisions, and **what** was tested vs blocked.

---

## 1. Quick 60-Second Project Summary

> "For the AccuKnox QA Trainee assessment, I completed both problem statements in one clean repository.
> First, I preserved the original `wisecow` app (Apache 2.0 license), wrote a minimal non-root `Dockerfile`, created Kubernetes manifests with resource limits, readiness/liveness probes, and a Challenge Goal TLS Ingress, and added a GitHub Actions CI/CD pipeline that runs tests, builds and pushes the image to GHCR, and supports optional Kubernetes deployment via repository secrets.
> Second, I built two production-style Python scripts: a system health monitor using `psutil` with configurable thresholds (default 80%) and timestamped logging, and an application health checker using `requests` with retries, timeouts, response-time reporting, and clear exit codes.
> Finally, I created a pytest suite separating mocked unit tests from real integration tests, plus a Google Sheets–compatible QA test case sheet that honestly marks Docker/K8s/TLS runtime checks as Blocked where local tooling wasn't installed."

---

## 2. Original Wisecow Inspection (Great Interview Talking Point!)

When I inspected `wisecow.sh` from `https://github.com/nyrahul/wisecow`, I found 4 real-world bugs/gotchas that break naive Docker setups:

1. **CRLF Line Endings on Windows:** Checking out the repo on Windows converts `\n` to `\r\n`, causing `env: 'bash\r': No such file or directory` in Linux containers.
   - *Fix:* Added `.gitattributes` (`*.sh text eol=lf`), normalized `wisecow.sh` to LF, and added `sed -i 's/\r$//' /app/wisecow.sh` in the Dockerfile.
2. **`/usr/games` not in `PATH`:** On Debian/Ubuntu, `fortune` and `cowsay` install into `/usr/games`, which is omitted from the default non-login Docker `PATH`.
   - *Fix:* Set `ENV PATH="/usr/games:${PATH}"` in `Dockerfile`.
3. **OpenBSD `netcat` required:** `wisecow.sh` uses `nc -lN $SRVPORT`. Only `netcat-openbsd` supports `-N` (close socket after EOF). Also `fortunes-min` must be installed with `--no-install-recommends` so `fortune` has quotes.
   - *Fix:* Installed `fortune-mod`, `fortunes-min`, `cowsay`, and `netcat-openbsd`.
4. **Non-root user & FIFO pipe:** `wisecow.sh` runs `rm -f response && mkfifo response` in the working directory.
   - *Fix:* Granted `/app` ownership to the non-root user `wisecow` (UID `10001`). Also avoided `readOnlyRootFilesystem: true` in Kubernetes because creating that FIFO needs write access.

---

## 3. Component-by-Component Explanations

### A. Dockerfile & `.dockerignore`
- **Base image:** `debian:bookworm-slim` keeps image size small while providing official apt packages.
- **Layer optimization:** Combined `apt-get update`, `install --no-install-recommends`, `clean`, and `rm -rf /var/lib/apt/lists/*` into one `RUN` layer so deleted cache files don't bloat the image.
- **Security:** Runs as non-root `USER wisecow` (UID 10001) instead of `root`.
- **`.dockerignore`:** Keeps `.git`, tests, scripts, docs, K8s YAML, and local certs/keys out of the Docker build context — faster builds and zero secret leakage.
- **`HEALTHCHECK`:** Runs `nc -z -w 2 127.0.0.1 4499` inside the container (no need to bloat the image with `curl`).

### B. Kubernetes Manifests (`k8s/`)
- **`deployment.yaml`:**
  - Runs `replicas: 2` with `RollingUpdate` (`maxUnavailable: 0`) for zero-downtime updates.
  - Defines CPU/memory `requests` (`50m`, `64Mi`) and `limits` (`200m`, `128Mi`) so the scheduler places pods properly and runaway containers cannot starve the node.
  - Hardens pod security (`runAsNonRoot: true`, `allowPrivilegeEscalation: false`, `capabilities.drop: ["ALL"]`, `automountServiceAccountToken: false`, `seccompProfile: RuntimeDefault`).
  - **Why `tcpSocket` probes instead of `httpGet`?** Because the unmodified `wisecow.sh` prints `HTTP/1.1 200\n\n\n` (no `OK` reason phrase, no headers). Go's strict HTTP client inside kubelet can reject non-standard HTTP responses. `tcpSocket` verifies port `4499` is listening reliably without altering the original app.
- **`service.yaml`:**
  - `ClusterIP` service exposing port `80` internally and routing to container port `http` (`4499`). Works cleanly with both `kubectl port-forward` and Ingress.
- **`ingress.yaml` (Challenge Goal):**
  - Uses `ingressClassName: nginx` to route `https://wisecow.local/` to `wisecow-service:80`.
  - Terminates TLS using Kubernetes Secret `wisecow-tls` and redirects HTTP -> HTTPS (`ssl-redirect: "true"`).

### C. GitHub Actions CI/CD (`.github/workflows/ci-cd.yml`)
- **Three jobs:**
  1. `test`: Runs `pytest -v` (unit + integration + YAML/Dockerfile checks).
  2. `build-and-push`: Only runs if `test` passes. Builds with Docker Buildx + GitHub Actions cache (`type=gha`). Pushes to GHCR (`ghcr.io/<owner>/<repo>`) only on pushes to `main` (not PRs!), using lowercase repo name and both `latest` and immutable `sha-<commit>` tags.
  3. `deploy` (Challenge Goal): Safely skipped unless `vars.ENABLE_K8S_DEPLOY == 'true'`. Decodes `secrets.KUBECONFIG_BASE64`, applies manifests, updates the image to the exact immutable SHA tag (so Kubernetes always triggers a rollout!), waits for rollout status, and deletes the temporary kubeconfig in `if: always()`.
- **Security:** Minimal default `permissions: contents: read`; `packages: write` only on `build-and-push`. Zero hardcoded secrets.

### D. `scripts/system_health_monitor.py`
- Uses **`psutil`** for CPU, virtual memory, disk usage, and running process count (+ top memory consumers).
- Default threshold is **80%** for CPU, memory, and disk, all configurable via CLI flags.
- Boundary rule: alerts trigger when value is **strictly greater than** threshold (`>`), so `80.0%` is OK and `80.1%` alerts.
- Supports single-shot mode (default) and continuous mode (`--interval`, optional `--iterations`), plus `--json` output and timestamped log files.
- Exit codes: `0` = healthy, `1` = alert triggered, `2` = invalid input/error.

### E. `scripts/application_health_checker.py`
- Uses **`requests`** to check any HTTP/HTTPS URL passed on the CLI.
- Strictly validates URL scheme (`http`/`https`) and hostname before sending requests.
- Considers `200–399` healthy by default (or exact `--expected-status` if specified).
- Measures response time in milliseconds with `time.perf_counter()` (monotonic clock — unaffected by system clock changes).
- Handles `Timeout`, `ConnectionError`, `SSLError`, `InvalidURL`, and general `RequestException` gracefully.
- Supports `--timeout`, `--retries`, `--retry-delay`, `--insecure` (for local self-signed TLS only, with a warning logged), and `--json`.
- Exit codes: `0` = UP, `1` = DOWN, `2` = invalid input.

### F. Automated Testing (`tests/`)
- **Mocked unit tests** (`unittest.mock.patch`) test every branch deterministically — including rare conditions like 95% CPU, HTTP 503, timeouts, SSL errors, `PermissionError`, and retry recovery — fast and without external dependencies.
- **Integration tests** (`@pytest.mark.integration`) use real `psutil` calls and a real in-process Python `HTTPServer` bound to `127.0.0.1:0` (ephemeral port) to verify end-to-end behavior.
- **Static config validation tests** parse YAML manifests, inspect Dockerfile/script invariants, and verify workflow permissions/secret hygiene without needing Docker or Kubernetes installed.

---

## 4. Likely Interview Questions & Sample Answers

1. **Q: Why did you separate mocked unit tests from integration tests?**
   - *A:* Mocked unit tests are fast, deterministic, and let us simulate edge cases (like 503 responses, timeouts, or 95% CPU) safely without stressing a machine or relying on external servers. Integration tests confirm our code actually works with real OS metrics and real TCP/HTTP sockets. Keeping them marked with `@pytest.mark.integration` lets teams run fast unit tests on every commit or full tests when needed.

2. **Q: What is the difference between a `readinessProbe` and a `livenessProbe`?**
   - *A:* A `readinessProbe` tells Kubernetes when a pod is ready to receive traffic from a Service (if it fails, the pod is temporarily removed from Service endpoints). A `livenessProbe` checks whether the container is stuck or unhealthy (if it fails repeatedly, kubelet restarts the container).

3. **Q: What happens if a pod exceeds its memory limit vs CPU limit?**
   - *A:* Exceeding the CPU limit causes **CPU throttling** (slower execution, pod stays alive). Exceeding the memory limit causes the kernel to **OOMKill** (terminate and restart) the container.

4. **Q: Why did you tag Docker images with `sha-<commit>` instead of only `latest`?**
   - *A:* `latest` is mutable — hard to trace which code is running or roll back quickly. Tagging with the Git commit SHA makes every deployment reproducible, auditable, and forces Kubernetes to pull/roll out the new image cleanly even with `imagePullPolicy: IfNotPresent`.

5. **Q: Why are some test cases marked `Blocked` or `Not Run` in `test_cases.csv`?**
   - *A:* In QA, reporting integrity is critical. Docker Desktop, WSL2, `kubectl`, and a Kubernetes cluster are not installed on this workstation, so runtime container/cluster/TLS tests were honestly marked `Blocked` with the exact reason and commands needed to execute them once prerequisites are installed.
