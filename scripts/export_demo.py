"""Run the Berry Crunch workflow with local inputs and export the resulting records."""

from pathlib import Path
import secrets
import sys
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from artworkiq.api import create_app


def request(response):
    response.raise_for_status()
    return response


def main():
    pdf = ROOT / "output" / "pdf"
    audit = ROOT / "output" / "audit"
    pdf.mkdir(parents=True, exist_ok=True)
    audit.mkdir(parents=True, exist_ok=True)
    password = secrets.token_urlsafe(24)
    with TemporaryDirectory(prefix="artworkiq-demo-") as storage, TestClient(create_app(storage, team_passwords={"design": password})) as client:
        request(client.post("/api/auth/design/login", json={"username": "design", "password": password}))
        project = request(client.post("/api/demo")).json()
        base = f"/api/projects/{project['id']}"
        for row in project["revision"]["rows"]:
            if row["status"] == "ready":
                request(client.patch(f"{base}/rows/{row['id']}", json={"decision": "accept"}))
        request(client.post(f"{base}/approve"))
        exports = {
            pdf / "berry-crunch-revision-brief.pdf": "brief.pdf",
            pdf / "berry-crunch-review-casebook.pdf": "casebook.pdf",
            audit / "berry-crunch-revision-contract.json": "contract.json",
            audit / "berry-crunch-revision-brief.csv": "brief.csv",
            audit / "berry-crunch-audit.json": "audit.json",
        }
        for variant in ("a", "b"):
            result = request(client.post(f"{base}/demo-proof/{variant}")).json()["proofs"][-1]
            exports[pdf / f"proof-{variant}-verification-report.pdf"] = f"compliance.pdf?proof_id={result['id']}"
            print(result["filename"], result["readiness"], result["counts"])
        for destination, endpoint in exports.items():
            response = request(client.get(f"{base}/exports/{endpoint}"))
            destination.write_bytes(response.content)


if __name__ == "__main__":
    main()
