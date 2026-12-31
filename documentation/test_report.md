# Test Execution Report

**Date:** 2026-12-31  
**Environment:** Windows (PowerShell 5.1), Python 3.14.4, `.venv` (`pytest 9.2.0`, `psutil 7.2.2`, `requests 2.34.2`, `PyYAML 6.0.5`)  
**Tooling Limitations:** WSL2, Docker Desktop, `kubectl`, and local Kubernetes (`minikube`/`kind`) are **not installed** on the local Windows workstation; Docker, ephemeral `kind` Kubernetes, `ingress-nginx`, self-signed TLS, and Linux `pytest` execution were instead verified on GitHub-hosted `ubuntu-latest` runners.

> **Integrity Notice:** Every result below reflects an actual command or GitHub Actions job verified in this session. Raw artifact files require GitHub authentication to download via API, so sub-details captured with `set +e` are explicitly noted for artifact review rather than guessed.

---

## 1. Automated `pytest` Summary

Command executed:
```powershell
.\.venv\Scripts\pytest.exe -v
```

Result: **81 passed, 0 failed, 0 skipped in 4.85s** (exit code `0`)

| Test File | Category | Passed | Failed | Skipped | Notes |
|---|---|---:|---:|---:|---|
| `tests/test_system_health_monitor.py` | Mocked unit tests | 27 | 0 | 0 | Threshold validation, boundary (`80.0%` vs `80.1%`), alerts, error handling, continuous loop, CLI, logging, JSON |
| `tests/test_system_health_monitor.py` | Real OS integration (`@pytest.mark.integration`) | 2 | 0 | 0 | Live `psutil` collection and real CLI log file generation |
| `tests/test_application_health_checker.py` | Mocked unit tests | 39 | 0 | 0 | URL validation, 2xx/3xx/4xx/5xx, `--expected-status`, timeout, connection error, SSL error, retry recovery, CLI, JSON |
| `tests/test_application_health_checker.py` | Real HTTP integration (`@pytest.mark.integration`) | 4 | 0 | 0 | In-process `HTTPServer` on `127.0.0.1:0` testing HTTP 200, HTTP 500, real timeout (`0.1s` vs `0.5s` delay), and closed-port connection refusal |
| `tests/test_configs_validation.py` | Static config validation | 9 | 0 | 0 | `wisecow.sh` LF endings, Apache 2.0 `LICENSE`, `Dockerfile`, `.dockerignore`, `k8s/*.yaml`, `.github/kind-config.yaml`, `.github/workflows/ci-cd.yml` |
| **Total** | | **81** | **0** | **0** | |

---

## 2. Manual CLI Smoke Checks Executed

| Command | Exit Code | Observed Output (Actual) | Result |
|---|---:|---|---|
| `python scripts/system_health_monitor.py --cpu-interval 0.2 --top-processes 3 --no-log-file` | `1` | `Host=<redacted-host> (Windows) \| CPU=3.30% (limit 80.00%) \| Memory=81.40% (13084.7/16069.2 MB, limit 80.00%) \| Disk[C:\]=38.60% (183.36/475.29 GB, limit 80.00%) \| Processes=4` followed by `ALERT: Memory usage is 81.40%, exceeding threshold of 80.00%.` | Pass (real alert triggered; hostname redacted for public sharing) |
| `python scripts/system_health_monitor.py --cpu-interval 0.1 --top-processes 2 --no-log-file --json` | `1` | Valid JSON on `stdout` (`status: "ALERT"`, `cpu_percent: 5.3`, `memory_percent: 82.2`, `disk_percent: 38.6`, `process_count: 6`); 2 log lines cleanly isolated on `stderr` | Pass |
| `python scripts/application_health_checker.py "not-a-url" --no-log-file` | `2` | `ERROR \| Invalid input: Invalid URL scheme ''. Only 'http' and 'https' are supported.` | Pass |

---

## 3. Defects Found and Fixed During Testing

1. **Log lines mixed into `--json` stdout:** Both Python scripts originally wrote `logging.StreamHandler(sys.stdout)` even when `--json` was passed, which caused `json.loads()` to fail in `test_main_json_output`.
   - *Fix:* Added `use_stderr=args.json` to `setup_logger()` in both scripts so `--json` emits clean machine-readable JSON on `stdout` and logs on `stderr`.
2. **Sandbox proxy intercepted loopback integration tests:** `http_proxy=http://127.0.0.1:63817` caused `requests.get("http://127.0.0.1:<port>")` in `TestApplicationHealthIntegration` to receive HTTP `400` from the proxy instead of reaching the in-process `HTTPServer`.
   - *Fix:* Added an autouse fixture in `TestApplicationHealthIntegration` setting `NO_PROXY=127.0.0.1,localhost` (without disabling corporate proxy support in the production script).
3. **Windows loopback connection refusal timing (~2s):** On Windows, connecting to a closed loopback port exceeded `timeout=1.0`, returning `Request timed out` instead of `Connection failed`.
   - *Fix:* Updated the closed-port integration test timeout to `5.0s` to verify real `Connection failed`, and added a dedicated `test_real_timeout_is_down` integration test hitting a `0.5s` delayed endpoint with `timeout=0.1s`.

---

## 4. GitHub Actions Live CI Verification (Run `52912568705`)

- **Repository:** https://github.com/mdsaidanima/AccuKnox-QA-Assessment
- **Workflow Run:** https://github.com/mdsaidanima/AccuKnox-QA-Assessment/actions/runs/52912568705
- **Commit:** `188dbbe1afb52cc498dfd4a0fb7226cf814d60ea`
- **Overall Conclusion:** **`success`** (`06:00:44Z` → `06:04:07Z`)

| Job | Status | Conclusion | Duration | Key Verified Checks |
|---|---|---|---|---|
| `Python Tests & Static Validation (Linux)` | completed | **success** | 14s | Linux `pytest -v`, real Linux `system_health_monitor.py`, artifact `python-linux-test-logs` (`id=18308053883`, 4,445 bytes) |
| `Docker, Kind K8s & TLS Integration Tests` | completed | **success** | 2m 09s | `docker build`, non-root `uid=10001`, 3 sequential `<pre>` HTTP checks, ephemeral `kind` cluster, `2` ready replicas, Service `port-forward`, pod self-healing, `ingress-nginx` (`controller-v1.15.1`), self-signed TLS cert (`wisecow-tls`), HTTP→HTTPS redirect, HTTPS `--cacert`, untrusted TLS rejection, cluster cleanup, artifact `integration-test-logs` (`id=18308054342`, 15,566 bytes) |
| `Build & Push Image to GHCR` | completed | **success** | 40s | Built & pushed `ghcr.io/mdsaidanima/accuknox-qa-assessment` (`latest` and `sha-188dbbe1afb52cc498dfd4a0fb7226cf814d60ea`), both verified publicly pullable (`HTTP 200`, digest `sha256:a461f0e51e73c57b10a4811fb9d15099f7cc70fcb5a7d3da3b981179ade1ff84`) |
| `Deploy to Persistent Kubernetes (Optional)` | completed | **skipped** | — | Expected: no persistent external cluster / `ENABLE_K8S_DEPLOY` configured |

> **Important Distinction:** Job 2 runs against a **temporary ephemeral `kind` cluster** created and destroyed within the runner. Job 4 (persistent external CD) remains optional and `skipped`.

---

## 5. Test Cases Breakdown (`documentation/test_cases.csv`)

Total documented test cases: **41**

| Status | Count | Test Areas |
|---|---:|---|
| **Pass** | 39 | Local Windows `pytest` (81 tests) & CLI smoke checks + verified GitHub Actions Run `52912568705` (Linux monitor, Docker build/non-root/HTTP/sequential, `kind` K8s deploy/Service/self-healing, self-signed TLS Ingress, GHCR push) |
| **Blocked** | 0 | All previously blocked Docker/K8s/TLS checks executed and passed on GitHub-hosted Ubuntu runners |
| **Not Run** | 2 | `TC-CI-03` (no Pull Request opened yet), `TC-AHC-11` (informational `set +e` capture ran in CI; download artifact `integration-test-logs` to confirm exact exit code/JSON before marking Pass) |

See [test_cases.csv](file:///c:/Users/mdsai/AccuKnox-QA-Assessment/documentation/test_cases.csv) for full details per case.
