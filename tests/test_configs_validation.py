"""Static configuration validation tests for Wisecow, Docker, K8s, and CI/CD.

Note: These tests validate file structure, syntax, required fields, and basic
security practices WITHOUT requiring a live Docker daemon or Kubernetes cluster.
They do NOT replace runtime `docker build`, `kubectl apply`, or live TLS tests.
"""

from __future__ import annotations

from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_yaml(relative_path: str) -> dict:
    file_path = REPO_ROOT / relative_path
    assert file_path.exists(), f"Missing required file: {relative_path}"
    data = yaml.safe_load(file_path.read_text(encoding="utf-8"))
    assert isinstance(data, dict), f"Expected YAML mapping in {relative_path}"
    return data


class TestWisecowSourceAndLicense:
    """Validate original Wisecow script and license preservation."""

    def test_wisecow_script_uses_lf_line_endings(self) -> None:
        raw = (REPO_ROOT / "wisecow.sh").read_bytes()
        assert b"\r\n" not in raw, "wisecow.sh must use LF endings for Linux containers"
        text = raw.decode("utf-8")
        assert "SRVPORT=4499" in text
        assert "cowsay" in text
        assert "fortune" in text
        assert "nc -lN" in text

    def test_apache_license_preserved(self) -> None:
        license_text = (REPO_ROOT / "LICENSE").read_text(encoding="utf-8")
        assert "Apache License" in license_text
        assert "Version 2.0" in license_text


class TestDockerConfiguration:
    """Validate Dockerfile and .dockerignore best practices."""

    def test_dockerfile_contents(self) -> None:
        content = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
        assert "FROM debian:bookworm-slim" in content
        assert "fortune-mod" in content
        assert "fortunes-min" in content
        assert "cowsay" in content
        assert "netcat-openbsd" in content
        assert "/usr/games" in content
        assert "EXPOSE 4499" in content
        assert "USER wisecow" in content
        assert "HEALTHCHECK" in content
        assert "rm -rf /var/lib/apt/lists/*" in content

    def test_dockerignore_excludes_sensitive_and_non_runtime_files(self) -> None:
        entries = {
            line.strip()
            for line in (REPO_ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith("#")
        }
        for expected in (".git", ".github", "tests", "scripts", "k8s", "documentation", "*.key"):
            assert expected in entries, f".dockerignore should exclude {expected}"


class TestKubernetesManifests:
    """Validate Kubernetes Deployment, Service, and Ingress YAML manifests."""

    def test_deployment_manifest(self) -> None:
        doc = _load_yaml("k8s/deployment.yaml")
        assert doc["apiVersion"] == "apps/v1"
        assert doc["kind"] == "Deployment"
        assert doc["metadata"]["name"] == "wisecow-deployment"

        spec = doc["spec"]
        assert spec["replicas"] >= 1
        assert spec["selector"]["matchLabels"]["app"] == "wisecow"

        pod_spec = spec["template"]["spec"]
        assert pod_spec["securityContext"]["runAsNonRoot"] is True
        container = pod_spec["containers"][0]
        assert container["image"] == "ghcr.io/mdsaidanima/accuknox-qa-assessment:latest"
        assert container["ports"][0]["containerPort"] == 4499
        assert "requests" in container["resources"]
        assert "limits" in container["resources"]
        assert "cpu" in container["resources"]["requests"]
        assert "memory" in container["resources"]["requests"]
        assert "cpu" in container["resources"]["limits"]
        assert "memory" in container["resources"]["limits"]
        assert "readinessProbe" in container
        assert "livenessProbe" in container
        assert container["securityContext"]["allowPrivilegeEscalation"] is False

    def test_service_manifest(self) -> None:
        doc = _load_yaml("k8s/service.yaml")
        assert doc["apiVersion"] == "v1"
        assert doc["kind"] == "Service"
        assert doc["metadata"]["name"] == "wisecow-service"
        assert doc["spec"]["selector"]["app"] == "wisecow"
        port_spec = doc["spec"]["ports"][0]
        assert port_spec["port"] == 80
        assert port_spec["targetPort"] == "http"

    def test_ingress_tls_manifest(self) -> None:
        doc = _load_yaml("k8s/ingress.yaml")
        assert doc["apiVersion"] == "networking.k8s.io/v1"
        assert doc["kind"] == "Ingress"
        assert doc["spec"]["ingressClassName"] == "nginx"
        assert len(doc["spec"]["tls"]) == 1
        assert doc["spec"]["tls"][0]["secretName"] == "wisecow-tls"
        backend = doc["spec"]["rules"][0]["http"]["paths"][0]["backend"]["service"]
        assert backend["name"] == "wisecow-service"
        assert backend["port"]["number"] == 80


class TestGitHubActionsWorkflow:
    """Validate GitHub Actions CI/CD workflow YAML and security practices."""

    def test_kind_config_manifest(self) -> None:
        doc = _load_yaml(".github/kind-config.yaml")
        assert doc["kind"] == "Cluster"
        mappings = doc["nodes"][0]["extraPortMappings"]
        container_ports = {m["containerPort"] for m in mappings}
        assert container_ports == {80, 443}

    def test_workflow_structure_and_permissions(self) -> None:
        raw_text = (REPO_ROOT / ".github/workflows/ci-cd.yml").read_text(encoding="utf-8")
        doc = yaml.safe_load(raw_text)
        assert doc["name"] == "Wisecow CI/CD"

        # PyYAML parses the bare key `on` as boolean True in YAML 1.1
        triggers = doc.get("on") or doc.get(True)
        assert "push" in triggers
        assert "main" in triggers["push"]["branches"]

        assert doc["permissions"]["contents"] == "read"
        jobs = doc["jobs"]
        assert "test" in jobs
        assert "integration-test" in jobs
        assert "build-and-push" in jobs
        assert "deploy" in jobs

        integration_job = jobs["integration-test"]
        assert integration_job["needs"] == "test"
        assert "helm/kind-action" in raw_text
        assert "kind load docker-image" in raw_text
        assert "ingress-nginx" in raw_text
        assert "openssl req -x509" in raw_text
        assert "actions/upload-artifact@v4" in raw_text
        assert "kind delete cluster" in raw_text

        build_job = jobs["build-and-push"]
        assert build_job["needs"] == ["test", "integration-test"]
        assert build_job["permissions"]["packages"] == "write"
        assert "ghcr.io" in raw_text
        assert "${GITHUB_REPOSITORY,,}" in raw_text
        assert "secrets.GITHUB_TOKEN" in raw_text

        deploy_job = jobs["deploy"]
        assert "vars.ENABLE_K8S_DEPLOY == 'true'" in deploy_job["if"]
        assert "secrets.KUBECONFIG_BASE64" in raw_text
        assert "kubectl set image --local" in raw_text
        # Basic sanity check against hardcoded tokens/keys
        assert "ghp_" not in raw_text
        assert "BEGIN PRIVATE KEY" not in raw_text
