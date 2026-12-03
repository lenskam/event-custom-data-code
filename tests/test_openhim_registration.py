import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def load_registration_payload():
    path = ROOT / "event-orgunit-custom-code-mediator.json"
    return json.loads(path.read_text())


class TestOpenHIMRegistration:
    def test_payload_uses_openhim_mediator_schema(self):
        payload = load_registration_payload()

        assert set(payload) >= {"urn", "version", "name", "endpoints"}
        assert "mediators" not in payload
        assert "channels" not in payload

        endpoint = payload["endpoints"][0]
        route = payload["defaultChannelConfig"][0]["routes"][0]

        assert endpoint["host"] == "event-custom-data-code"
        assert endpoint["port"] == "3005"
        assert endpoint["host"] == route["host"]
        assert endpoint["port"] == route["port"]

    def test_deploy_script_posts_to_mediators_endpoint(self):
        script = (ROOT / "deploy.sh").read_text()

        assert "/mediators" in script
        assert "/api/mediators" not in script
        assert "--data-binary" in script
        assert "event-orgunit-custom-code-mediator.json" in script
        assert "HTTP_CODE" in script
        assert "OpenHIM mediator registration failed" in script

    def test_deploy_script_falls_back_to_local_auth(self):
        script = (ROOT / "deploy.sh").read_text()

        assert "/authenticate/local" in script
        assert "COOKIE_JAR" in script
        assert "Basic auth was rejected" in script

    def test_deployment_docs_use_mediators_endpoint(self):
        docs = (ROOT / "DEPLOYMENT.md").read_text()

        assert "/mediators" in docs
        assert "/api/mediators" not in docs
        assert "admin email" in docs

    def test_env_example_uses_https_and_placeholder_password(self):
        env_example = (ROOT / ".env.example").read_text()

        assert "OPENHIM_ADMIN_URL=https://" in env_example
        assert "OPENHIM_ADMIN_PASS=change-me" in env_example
