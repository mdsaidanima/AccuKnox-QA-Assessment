# AccuKnox QA Trainee Practical Assessment

A complete, beginner-friendly, reproducible solution covering **Wisecow containerization, Kubernetes deployment, GitHub Actions CI/CD, Challenge Goal TLS Ingress, Python system/application monitoring scripts, automated `pytest` tests, and QA documentation**.

---

## 1. Project Overview

This repository completes both problem statements of the AccuKnox QA Trainee Practical Assessment:

1. **Problem Statement 1 (DevOps / Containerization & Kubernetes):** Containerizes the original [nyrahul/wisecow](https://github.com/nyrahul/wisecow) application (preserving its Apache 2.0 license and source behavior), defines Kubernetes Deployment/Service/TLS Ingress manifests, and automates testing and container builds with GitHub Actions to GitHub Container Registry (GHCR).
2. **Problem Statement 2 (Python Scripting & QA):** Provides two production-ready CLI scripts (`system_health_monitor.py` and `application_health_checker.py`) backed by 80 automated `pytest` tests (mocked unit, static config validation, and real integration tests) plus a Google Sheets/Excel-ready manual test case matrix.

---

## 2. Assessment Objectives

- Optimize and harden a `Dockerfile` for Wisecow with `.dockerignore` and non-root execution.
- Define Kubernetes `Deployment`, `Service`, and Challenge Goal HTTPS/TLS `Ingress` manifests.
- Automate testing, Docker image build, and GHCR push via GitHub Actions (with optional CD gated by variables/secrets).
- Monitor CPU, memory, disk usage, and running processes with configurable thresholds (default `80%`).
- Check HTTP/HTTPS application health with response times, retries, timeouts, logging, and exit codes.
- Document genuine, unfabricated QA test cases and execution results.

---

## 3. Technologies Used

| Category | Tools / Libraries |
|---|---|
| Application | Bash, `fortune-mod`, `fortunes-min`, `cowsay`, `netcat-openbsd` |
| Containerization | Docker (`debian:bookworm-slim`), `.dockerignore` |
| Orchestration | Kubernetes (`Deployment`, `Service`, `Ingress` with NGINX) |
| CI/CD & Registry | GitHub Actions, Docker Buildx, GitHub Container Registry (`ghcr.io`) |
| Python Scripts | Python 3, `psutil`, `requests` |
| Testing & QA | `pytest`, `unittest.mock`, `PyYAML`, CSV test matrix |
| Docs & Diagrams | Markdown, Mermaid |

---

## 4. Architecture Diagram

```mermaid
flowchart LR
    Dev["Developer Push / PR to main"] --> GHA["GitHub Actions (ubuntu-latest)"]
    subgraph Pipeline["4-Job CI/CD Pipeline"]
        T["Job 1: test (Linux pytest + system_health_monitor)"]
        I["Job 2: integration-test (Docker + Ephemeral kind K8s + ingress-nginx + TLS)"]
        B["Job 3: build-and-push (GHCR: latest + sha-tag)"]
        D["Job 4: deploy (Optional Persistent External K8s CD)"]
        T --> I --> B --> D
    end
    GHA --> T
    T -.-> A1["Artifact: python-linux-test-logs"]
    I -.-> A2["Artifact: integration-test-logs"]
    B --> GHCR["ghcr.io/mdsaidanima/accuknox-qa-assessment"]

    subgraph Ephemeral["Job 2: Ephemeral kind Cluster (Deleted After Test)"]
        K_ING["ingress-nginx + Self-Signed TLS"] --> K_SVC["wisecow-service :80 -> :4499"]
        K_SVC --> K_PODS["2x Wisecow Pods (non-root)"]
    end
    I --- Ephemeral

    subgraph Persistent["Job 4: Persistent Cluster (Only if ENABLE_K8S_DEPLOY=true)"]
        P_ING["Ingress (wisecow-ingress / wisecow-tls)"] --> P_SVC["wisecow-service :80 -> :4499"]
        P_SVC --> P_PODS["2x Wisecow Pods"]
    end
    D -.-> Persistent
```

---

## 5. Repository Structure

```text
AccuKnox-QA-Assessment/
├── .github/
│   ├── kind-config.yaml                 # Ephemeral kind cluster config for CI (ports 8081/8443)
│   └── workflows/ci-cd.yml              # 4-job CI/CD & integration testing workflow
├── k8s/
│   ├── deployment.yaml                  # K8s Deployment (probes, limits, securityContext)
│   ├── service.yaml                     # K8s ClusterIP Service (:80 -> :4499)
│   └── ingress.yaml                     # Challenge Goal HTTPS/TLS Ingress
├── scripts/
│   ├── __init__.py
│   ├── system_health_monitor.py         # CPU, memory, disk & process monitor
│   └── application_health_checker.py    # HTTP/HTTPS URL health checker
├── tests/
│   ├── __init__.py
│   ├── test_system_health_monitor.py    # Mocked unit + real OS integration tests
│   ├── test_application_health_checker.py # Mocked unit + real HTTPServer integration tests
│   └── test_configs_validation.py       # Static validation for Wisecow/Docker/K8s/CI
├── documentation/
│   ├── test_cases.csv                   # 41 test cases (Google Sheets / Excel compatible)
│   ├── test_report.md                   # Actual verified execution results & defects fixed
│   ├── setup_guide.md                   # Full Windows (WSL2) & Linux setup walkthrough
│   └── interview_notes.md               # Component explanations & interview Q&A
├── .dockerignore
├── .gitattributes                       # Enforces LF endings for Linux container safety
├── .gitignore                           # Excludes venv, logs, and TLS private keys
├── Dockerfile                           # Optimized non-root Wisecow image
├── LICENSE                              # Original Apache 2.0 license from nyrahul/wisecow
├── pytest.ini
├── requirements.txt
├── wisecow.sh                           # Original Wisecow script (LF normalized)
└── README.md
```

---

## 6. Prerequisites

- **Git** (2.x+)
- **Python 3.10+** (verified on Python `3.14.4`)
- **Docker Engine / Docker Desktop** (needed to build and run the Wisecow container)
- **WSL2** (on Windows, required for Docker Desktop WSL2 backend)
- **`kubectl`** and **`minikube`** or **`kind`** (free local Kubernetes clusters)
- **`openssl`** (optional, for generating a local self-signed TLS certificate)

---

## 7. Installation Instructions (Windows & Linux)

Detailed commands live in [documentation/setup_guide.md](documentation/setup_guide.md).

**Quick Python setup — Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

**Quick Python setup — Linux / WSL2:**
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

*(Windows users missing Docker/K8s: run `wsl --install -d Ubuntu`, install Docker Desktop, then `winget install -e --id Kubernetes.kubectl` and `winget install -e --id Kubernetes.minikube`.)*

---

## 8. Docker Build and Run Commands

```bash
# Build the optimized non-root image
docker build -t wisecow:local .

# Run container on port 4499
docker run -d --name wisecow-app -p 4499:4499 wisecow:local

# Check status, non-root UID, and response
docker ps
docker exec wisecow-app id
curl -i http://localhost:4499

# Clean up
docker stop wisecow-app && docker rm wisecow-app
```

> **Note:** `Dockerfile` sets `ENV PATH="/usr/games:${PATH}"`, installs `netcat-openbsd` (for `-lN`) and `fortunes-min` (for quote data), runs as UID `10001` (`wisecow`) with `/app` ownership so `mkfifo response` succeeds, and normalizes CRLF -> LF defensively.

---

## 9. Kubernetes Deployment Steps

```bash
# Start free local cluster and load the local image
minikube start --driver=docker
minikube image load wisecow:local

# Deploy Deployment and Service
kubectl apply -f k8s/deployment.yaml
kubectl apply -f k8s/service.yaml

# For local image testing without pulling from GHCR:
kubectl set image deployment/wisecow-deployment wisecow=wisecow:local
kubectl patch deployment wisecow-deployment -p '{"spec":{"template":{"spec":{"containers":[{"name":"wisecow","imagePullPolicy":"Never"}]}}}}'

# Verify rollout and pods
kubectl rollout status deployment/wisecow-deployment --timeout=120s
kubectl get deployments,pods,svc -l app=wisecow

# Access locally
kubectl port-forward svc/wisecow-service 8080:80
curl -i http://localhost:8080
```

> **Why `tcpSocket` probes?** The unmodified `wisecow.sh` sends `HTTP/1.1 200\n\n\n` without a reason phrase or headers, which strict HTTP clients can reject. `tcpSocket` on port `4499` reliably verifies the server is listening without modifying original app code.

---

## 10. CI/CD Configuration (GitHub Actions)

Workflow file: `.github/workflows/ci-cd.yml` (runs on free GitHub-hosted `ubuntu-latest` runners — no paid cloud resources required).

### Workflow Jobs

1. **Job 1 — `test` (Linux Python Testing):**
   - Runs `pytest -v --junitxml=ci-logs/pytest-results.xml` on Linux.
   - Runs `scripts/system_health_monitor.py` against the real Linux runner (`--disk-path / --json`), tolerating exit code `1` (threshold alert on busy shared runners) and failing on exit code `2` (real error).
   - Uploads artifact `python-linux-test-logs` (retained 14 days, `if: always()`).
2. **Job 2 — `integration-test` (Docker + Ephemeral `kind` Kubernetes + TLS):**
   - Builds `wisecow:ci`, runs the container, checks non-root UID (`10001`), sends 3 sequential HTTP requests, and runs `application_health_checker.py`.
   - Creates a temporary single-node **`kind`** cluster using [.github/kind-config.yaml](.github/kind-config.yaml) (`helm/kind-action@v1`) and loads `wisecow:ci`.
   - Deploys `k8s/deployment.yaml` (with `wisecow:ci`) and `k8s/service.yaml`, asserts `2` ready replicas, checks Service accessibility via `kubectl port-forward`, runs `application_health_checker.py`, and verifies pod self-healing after deleting one replica.
   - Installs `ingress-nginx` (`controller-v1.15.1`), generates a temporary self-signed certificate with `openssl` in `/tmp/wisecow-certs/`, creates `wisecow-tls`, applies `k8s/ingress.yaml`, verifies HTTP → HTTPS redirect, verifies HTTPS with `--cacert`, confirms untrusted TLS is rejected without `--cacert`, and tests `application_health_checker.py --insecure`.
   - Collects Kubernetes/pod/ingress diagnostics, deletes `/tmp/wisecow-certs/` and the `kind` cluster, and uploads artifact `integration-test-logs` (`if: always()`).
3. **Job 3 — `build-and-push` (GHCR Publishing):**
   - Runs only after `test` **and** `integration-test` pass.
   - Publishes to **`ghcr.io/mdsaidanima/accuknox-qa-assessment`** (computed dynamically in lowercase via `${GITHUB_REPOSITORY,,}`) with tags `latest` (on `main`) and immutable `sha-<full-commit>`.
   - Uses built-in `secrets.GITHUB_TOKEN` with `permissions: contents: read, packages: write` (skipped on `pull_request` — PRs build without pushing).
4. **Job 4 — `deploy` (Optional Persistent Continuous Deployment):**
   - Safely skipped unless repository variable `ENABLE_K8S_DEPLOY` is set to `true` and secret `KUBECONFIG_BASE64` is configured.
   - Applies the resolved immutable SHA image atomically via `kubectl set image --local ... | kubectl apply -f -` and deletes the temporary kubeconfig in `if: always()`.

### Ephemeral Kubernetes Testing vs. Persistent Continuous Deployment

| Aspect | Job 2: Ephemeral `kind` Testing | Job 4: Persistent External CD |
|---|---|---|
| **Purpose** | Verify Docker, K8s manifests, Service, self-healing, and TLS Ingress on every push/PR | Keep a long-running real cluster updated with the latest release on `main` |
| **Cluster Lifetime** | Temporary (created & deleted inside the runner job) | Persistent external cluster (managed outside GitHub Actions) |
| **Credentials Needed** | None (free GitHub-hosted Ubuntu runner) | `secrets.KUBECONFIG_BASE64` + `vars.ENABLE_K8S_DEPLOY=true` |
| **Cost** | Free | Depends on your cluster provider |

> **Note on `ingress-nginx`:** The upstream `ingress-nginx` project was retired in March 2026 (final release `controller-v1.15.1`). The workflow pins `controller-v1.15.1` for reproducible learning/CI verification on `kind`; for new production clusters, consider the Kubernetes Gateway API.

---

## 11. TLS Setup Instructions (Challenge Goal)

Manifest: `k8s/ingress.yaml` (`ingressClassName: nginx`, TLS secret `wisecow-tls`, host `wisecow.local`, `ssl-redirect: "true"`).

- **Status Distinction:**
  - ✅ **Static YAML validated** via `pytest` (`test_ingress_tls_manifest`).
  - ✅ **Self-signed TLS verified on ephemeral `kind` cluster** in GitHub Actions Run [`52912568705`](https://github.com/mdsaidanima/AccuKnox-QA-Assessment/actions/runs/52912568705) (`ingress-nginx` `controller-v1.15.1`, `wisecow-tls` secret, HTTP → HTTPS redirect, HTTPS `--cacert` `<pre>` check, and untrusted cert rejection without `--cacert`).
  - ⏸ **Production TLS (`cert-manager` / public CA) not deployed** (requires a public domain and persistent cluster).

Full local self-signed certificate steps and production `cert-manager` overview are documented in [documentation/setup_guide.md](documentation/setup_guide.md#7-https--tls-setup--challenge-goal). Never commit `*.key` or `*.crt` files (excluded by `.gitignore`).

---

## 12. Python Script Usage Examples

### A. System Health Monitor (`scripts/system_health_monitor.py`)
```bash
# Single check with default 80% thresholds (writes logs/system_health.log)
python scripts/system_health_monitor.py

# Custom thresholds and process limit
python scripts/system_health_monitor.py --cpu-threshold 75 --memory-threshold 85 --disk-threshold 90 --max-processes 300

# Continuous monitoring (every 10s, stop after 5 checks)
python scripts/system_health_monitor.py --interval 10 --iterations 5

# Machine-readable JSON on stdout (logs/alerts routed to stderr)
python scripts/system_health_monitor.py --json --no-log-file
```
Exit codes: `0` = all OK, `1` = threshold breached (alert), `2` = invalid input or error.

### B. Application Health Checker (`scripts/application_health_checker.py`)
```bash
# Basic check (default timeout=5s, retries=3)
python scripts/application_health_checker.py http://localhost:4499

# Custom timeout, retry, and exact status code
python scripts/application_health_checker.py https://example.com --timeout 3 --retries 2 --expected-status 200

# Local self-signed TLS test (logs security warning)
python scripts/application_health_checker.py https://wisecow.local:8443 --insecure

# JSON output
python scripts/application_health_checker.py http://localhost:8080 --json --no-log-file
```
Exit codes: `0` = UP, `1` = DOWN, `2` = invalid URL/arguments.

---

## 13. Testing Instructions

```bash
# Run full suite (80 tests: mocked unit + static validation + integration)
pytest -v

# Run only mocked unit tests and static config checks (skip live OS/HTTP tests)
pytest -m "not integration" -v

# Run only real OS / HTTPServer integration tests
pytest -m "integration" -v
```

For manual and automated QA traceability, import [documentation/test_cases.csv](documentation/test_cases.csv) into **Google Sheets** or **Microsoft Excel**.

---

## 14. Actual Verification Results

### Local Verification (Windows, Python `3.14.4`, `.venv`)
- **`pytest -v`:** **81 passed, 0 failed, 0 skipped in 4.85s**
  - `66` mocked unit tests (PASS)
  - `9` static config validation tests for Wisecow/Docker/K8s/Ingress/kind/CI-CD (PASS)
  - `6` real integration tests (`psutil` host metrics + real `127.0.0.1` `HTTPServer` 200, 500, timeout, closed port) (PASS)
- **Live CLI smoke checks:**
  - `system_health_monitor.py`: Detected real host memory at `81.40%` (> `80.00%`), logged warning alert, exited with code `1`.
  - `system_health_monitor.py --json`: Verified pure valid JSON on `stdout`, logs cleanly on `stderr`.
  - `application_health_checker.py "not-a-url"`: Rejected cleanly with exit code `2`.

### GitHub Actions CI Verification (`ubuntu-latest`, Run [`52912568705`](https://github.com/mdsaidanima/AccuKnox-QA-Assessment/actions/runs/52912568705))
- **Overall Result:** **`success`** (`commit 188dbbe`, `2026-12-31T06:00:44Z → 06:04:07Z`)
  - **`test` (`Python Tests & Static Validation (Linux)`):** `success` (14s) — artifact `python-linux-test-logs`
  - **`integration-test` (`Docker, Kind K8s & TLS Integration Tests`):** `success` (2m 09s) — Docker build, non-root `uid=10001`, 3 sequential `<pre>` checks, ephemeral `kind` cluster (`2` ready replicas), Service `port-forward`, pod self-healing, `ingress-nginx` (`controller-v1.15.1`), self-signed TLS HTTPS verification, artifact `integration-test-logs`
  - **`build-and-push` (`Build & Push Image to GHCR`):** `success` (40s) — published public image **`ghcr.io/mdsaidanima/accuknox-qa-assessment`** (`latest` and `sha-188dbbe1afb52cc498dfd4a0fb7226cf814d60ea`, both verified `HTTP 200`, digest `sha256:a461f0e51e73c57b10a4811fb9d15099f7cc70fcb5a7d3da3b981179ade1ff84`)
  - **`deploy` (`Deploy to Persistent Kubernetes (Optional)`):** `skipped` (expected — no persistent external cluster configured)

### Remaining Not Run Items
- **`TC-CI-03`:** Pull Request build-without-push run (no PR opened yet).
- **`TC-AHC-11`:** Exact `application_health_checker.py` exit code/JSON against live `wisecow.sh` (step ran with `set +e`; download `integration-test-logs` artifact from GitHub Actions UI to verify before marking Pass).

Full report: [documentation/test_report.md](documentation/test_report.md).

---

## 15. Known Limitations

1. **Local workstation lacks Docker/WSL2/Kubernetes:** Runtime Docker, `kind` Kubernetes, and self-signed TLS checks are verified on GitHub-hosted Ubuntu runners rather than locally.
2. **Original `wisecow.sh` HTTP compliance:** Sends `HTTP/1.1 200\n\n\n<pre>...</pre>` without a reason phrase or `Content-Type` header and is single-threaded with a named pipe (`response`). Preserved intentionally to respect the original source requirement.
3. **Ephemeral vs. Persistent Kubernetes:** CI verifies Kubernetes deployment on a temporary `kind` cluster; persistent continuous deployment (`deploy` job) is intentionally `skipped` until an external cluster and `KUBECONFIG_BASE64` secret are configured.
4. **Production TLS & `ingress-nginx`:** CI verifies self-signed TLS with `ingress-nginx` `controller-v1.15.1` (retired upstream March 2026). Production deployments should use a public CA (`cert-manager`/Let's Encrypt) and consider the Kubernetes Gateway API.

---

## 16. GitHub Publishing Instructions

```bash
# 1. Initialize git repository (if not yet initialized)
git init -b main

# 2. Review status (ensure .venv/, logs/, and certs/ are ignored!)
git status

# 3. Stage and commit
git add .
git commit -m "Complete AccuKnox QA Trainee Practical Assessment"

# 4. Create public repository `AccuKnox-QA-Assessment` under `mdsaidanima`, then link and push:
git remote add origin https://github.com/mdsaidanima/AccuKnox-QA-Assessment.git
git push -u origin main
```

After pushing:
1. Check the **Actions** tab to verify `test`, `integration-test` (Docker + `kind` + TLS), and `build-and-push` succeed, and download the uploaded log artifacts (`python-linux-test-logs` and `integration-test-logs`).
2. Check **Packages** on your GitHub profile/repo for `ghcr.io/mdsaidanima/accuknox-qa-assessment` (`latest` and `sha-<commit>` tags).
3. Update `documentation/test_cases.csv` only **after** verifying actual GitHub Actions logs (do not mark tests `Pass` before execution succeeds).
4. Import `documentation/test_cases.csv` into Google Sheets for submission via Google Forms (set sharing permissions appropriately).

---

## 17. Original Application Attribution

- **Original Application:** Wisecow (`wisecow.sh`) by Rahul Jadhav — https://github.com/nyrahul/wisecow
- **Inspected Commit:** `32b220c9deecb46d621f6c849599d838b39ad488`
- **License:** Apache License 2.0 (preserved verbatim in [LICENSE](LICENSE))
