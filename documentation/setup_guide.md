# Setup Guide (Windows & Linux)

This guide gives step-by-step commands to install prerequisites, run the Python scripts, build and run the Wisecow Docker container, deploy to a local Kubernetes cluster, test HTTPS/TLS locally, and configure GitHub Actions CI/CD using free local tools only.

---

## 1. Current Workstation Environment (Verified)

During workspace setup on Windows, the following tools were checked:

| Tool | Status | Notes |
|---|---|---|
| Git | Installed | `git version 2.52.0.windows.1` |
| Python | Installed | `Python 3.14.4` (project `.venv` used for isolation) |
| WSL2 | Not installed | Required on Windows for Docker Desktop (WSL2 backend) |
| Docker Desktop | Not installed | Needed to build and run the Wisecow container |
| `kubectl` | Not installed | Needed to interact with Kubernetes clusters |
| `minikube` / `kind` | Not installed | Free local Kubernetes cluster options |

---

## 2. Installing Prerequisites on Windows

Run these commands in **PowerShell (Run as Administrator)** after reviewing each step. Restart your PC when prompted after installing WSL2.

### Step 2.1: Install WSL2 (Ubuntu)
```powershell
wsl --install -d Ubuntu
```
Restart Windows, open **Ubuntu** from the Start menu once to finish creating your Linux user, and verify:
```powershell
wsl --status
wsl -l -v
```

### Step 2.2: Install Docker Desktop
Download Docker Desktop for Windows from https://www.docker.com/products/docker-desktop/ or install via `winget`:
```powershell
winget install -e --id Docker.DockerDesktop
```
1. Launch **Docker Desktop**.
2. Go to **Settings -> General** and enable **Use the WSL 2 based engine**.
3. Go to **Settings -> Resources -> WSL Integration** and enable your Ubuntu distro.
4. Verify in a new terminal:
```powershell
docker --version
docker info
```

### Step 2.3: Install `kubectl` and `minikube` (or `kind`)
Using `winget`:
```powershell
winget install -e --id Kubernetes.kubectl
winget install -e --id Kubernetes.minikube
```
(Alternative lightweight cluster: `winget install -e --id Kubernetes.kind`)

Verify:
```powershell
kubectl version --client
minikube version
```

---

## 3. Installing Prerequisites on Linux (Ubuntu/Debian)

```bash
# 1. Core tools
sudo apt-get update
sudo apt-get install -y git python3 python3-venv python3-pip curl openssl

# 2. Docker Engine (official convenience script or Docker apt repo)
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker "$USER"
# Log out and back in so docker group membership applies

# 3. kubectl (stable release)
curl -LO "https://dl.k8s.io/release/$(curl -L -s https://dl.k8s.io/release/stable.txt)/bin/linux/amd64/kubectl"
sudo install -o root -g root -m 0755 kubectl /usr/local/bin/kubectl
rm -f kubectl

# 4. minikube (local single-node Kubernetes cluster)
curl -LO https://storage.googleapis.com/minikube/releases/latest/minikube-linux-amd64
sudo install minikube-linux-amd64 /usr/local/bin/minikube
rm -f minikube-linux-amd64
```

Verify:
```bash
docker --version
kubectl version --client
minikube version
```

---

## 4. Python Environment Setup

### Windows (PowerShell)
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### Linux / macOS / WSL2
```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

---

## 5. Build and Test Wisecow with Docker

From the repository root:

```bash
# Build the optimized image
docker build -t wisecow:local .

# Check image size and layers
docker images wisecow:local

# Run container in detached mode, mapping port 4499
docker run -d --name wisecow-app -p 4499:4499 wisecow:local

# Inspect status and startup logs
docker ps
docker logs wisecow-app

# Verify non-root execution inside the container
docker exec wisecow-app id

# Test HTTP response (use --http0.9 / -i because original wisecow.sh omits reason phrase/headers)
curl -i http://localhost:4499

# Or open http://localhost:4499 in your browser

# Clean up
docker stop wisecow-app
docker rm wisecow-app
```

---

## 6. Deploy Wisecow to Local Kubernetes (minikube)

```bash
# 1. Start local Kubernetes cluster
minikube start --driver=docker

# 2. Load the locally built image into minikube (avoids needing a remote registry for local testing)
minikube image load wisecow:local

# 3. Apply manifests (update image in k8s/deployment.yaml OR patch right after applying)
kubectl apply -f k8s/deployment.yaml
kubectl apply -f k8s/service.yaml

# If testing with the local image instead of GHCR:
kubectl set image deployment/wisecow-deployment wisecow=wisecow:local
kubectl patch deployment wisecow-deployment -p '{"spec":{"template":{"spec":{"containers":[{"name":"wisecow","imagePullPolicy":"Never"}]}}}}'

# 4. Verify rollout, pods, probes, and service
kubectl rollout status deployment/wisecow-deployment --timeout=120s
kubectl get deployments,pods,svc -l app=wisecow
kubectl describe deployment wisecow-deployment

# 5. Access the service via port-forwarding
kubectl port-forward svc/wisecow-service 8080:80
```
In another terminal, open `http://localhost:8080` or run:
```bash
curl -i http://localhost:8080
```

---

## 7. HTTPS / TLS Setup — Challenge Goal

### Step 7.1: Enable Ingress Controller (NGINX)

**On minikube:**
```bash
minikube addons enable ingress
kubectl get pods -n ingress-nginx
```

**On kind or other clusters** *(note: `ingress-nginx` was retired upstream in March 2026; `controller-v1.15.1` is its final pinned release)*:
```bash
kubectl apply -f https://raw.githubusercontent.com/kubernetes/ingress-nginx/controller-v1.15.1/deploy/static/provider/kind/deploy.yaml
kubectl wait --namespace ingress-nginx \
  --for=condition=ready pod \
  --selector=app.kubernetes.io/component=controller \
  --timeout=180s
```

### Step 7.2: Local Testing with a Self-Signed Certificate

> **Warning:** Never commit private keys (`*.key`) or local certificates (`*.crt`) to Git. The `.gitignore` file already excludes `certs/`, `*.key`, `*.crt`, and `*.pem`.

```bash
mkdir -p certs

# Generate a self-signed X.509 certificate with SAN matching wisecow.local
openssl req -x509 -nodes -days 365 -newkey rsa:2048 \
  -keyout certs/wisecow.key \
  -out certs/wisecow.crt \
  -subj "/CN=wisecow.local/O=AccuKnox-QA-Assessment" \
  -addext "subjectAltName=DNS:wisecow.local"

# Create the Kubernetes TLS secret referenced by k8s/ingress.yaml
kubectl create secret tls wisecow-tls \
  --cert=certs/wisecow.crt \
  --key=certs/wisecow.key

# Apply the Ingress manifest
kubectl apply -f k8s/ingress.yaml
kubectl get ingress wisecow-ingress
```

### Step 7.3: Map Hostname and Verify HTTPS
1. Find the Ingress IP:
   - minikube: `minikube ip`
   - Or port-forward the ingress controller:
     ```bash
     kubectl port-forward -n ingress-nginx svc/ingress-nginx-controller 8443:443 8081:80
     ```
2. Add an entry to your hosts file:
   - Linux/macOS/WSL: `/etc/hosts` -> `127.0.0.1 wisecow.local` (or `<minikube-ip> wisecow.local`)
   - Windows (Admin): `C:\Windows\System32\drivers\etc\hosts` -> `127.0.0.1 wisecow.local`
3. Test HTTP -> HTTPS redirect and TLS connection:
   ```bash
   # Verify HTTP redirects to HTTPS
   curl -i http://wisecow.local:8081

   # Verify HTTPS using the self-signed certificate (-k trusts self-signed for local test only)
   curl -k -i https://wisecow.local:8443

   # Or trust your specific CA cert explicitly (safer than -k)
   curl --cacert certs/wisecow.crt -i https://wisecow.local:8443

   # Check with our health checker script (for self-signed local cert)
   python scripts/application_health_checker.py https://wisecow.local:8443 --insecure
   ```

### Step 7.4: Production TLS with cert-manager (Overview)
For a real public domain on a cloud cluster:
1. Install `cert-manager` via Helm or official YAML manifests.
2. Create a `ClusterIssuer` pointing to Let's Encrypt ACME (HTTP-01 or DNS-01 solver).
3. Update `spec.tls[].hosts` and `spec.rules[].host` in `k8s/ingress.yaml` to your real domain.
4. Uncomment `cert-manager.io/cluster-issuer: "letsencrypt-prod"` in `k8s/ingress.yaml`.
5. `cert-manager` automatically issues and renews the `wisecow-tls` secret.

---

## 8. GitHub Actions CI/CD Setup

The workflow `.github/workflows/ci-cd.yml` runs automatically on pushes and pull requests to `main` (target repo: `https://github.com/mdsaidanima/AccuKnox-QA-Assessment`):

1. **Test Job (`test`):** Runs `pytest -v` (with JUnit XML + log artifacts) and executes `system_health_monitor.py` on Linux.
2. **Integration Test Job (`integration-test`):** Builds the Docker image, verifies the running container, spins up an **ephemeral `kind` Kubernetes cluster** (`.github/kind-config.yaml`), deploys manifests, checks Service accessibility + pod self-healing, installs `ingress-nginx` (`controller-v1.15.1`), generates a temporary self-signed cert, verifies HTTP → HTTPS redirect and HTTPS connectivity, cleans up the cluster, and uploads all logs as `integration-test-logs`.
3. **Build & Push Job (`build-and-push`):** Runs after both test jobs succeed. On pushes to `main` (and manual runs), pushes `latest` and `sha-<commit>` tags to **`ghcr.io/mdsaidanima/accuknox-qa-assessment`** using built-in `secrets.GITHUB_TOKEN` (`packages: write`).
   - Make sure **Settings -> Actions -> General -> Workflow permissions** allows **Read and write permissions**.
4. **Deploy Job (`deploy` — Optional Persistent CD):** Targets an external persistent cluster (distinct from Job 2's temporary `kind` cluster). Runs only when:
   - Repository variable `ENABLE_K8S_DEPLOY` is set to `true` (**Settings -> Secrets and variables -> Actions -> Variables**).
   - Repository secret `KUBECONFIG_BASE64` contains a base64-encoded kubeconfig for a reachable Kubernetes cluster (**Settings -> Secrets and variables -> Actions -> Secrets**).
   - Optional variable `K8S_NAMESPACE` (defaults to `default`).

To encode a kubeconfig safely (do NOT commit or paste into chat):
```bash
# Linux/macOS
base64 -w 0 ~/.kube/config

# Windows PowerShell
[Convert]::ToBase64String([IO.File]::ReadAllBytes("$env:USERPROFILE\.kube\config"))
```
