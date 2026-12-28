import pytest

from filters import classify_path, contains_secret


@pytest.mark.parametrize("path", [
    ".env", ".env.production", "config/.env.local", "certs/server.pem", "deploy/id_rsa",
    "keys/app.key", "config/secrets.yaml", "aws/credentials", "infra/terraform.tfstate", "store.p12",
])
def test_sensitive_paths_are_skipped(path):
    assert classify_path(path) == "sensitive_file"


@pytest.mark.parametrize("path", [
    "package-lock.json", "poetry.lock", "logo.png", "dist/bundle.js", "web/node_modules/x/index.js",
])
def test_noise_paths_are_skipped(path):
    assert classify_path(path) == "ignored_file"


@pytest.mark.parametrize("path", ["src/app.py", "src/main/java/com/example/Foo.java", "web/src/UserCard.jsx"])
def test_normal_paths_pass(path):
    assert classify_path(path) is None


def test_reviewignore_patterns():
    assert classify_path("src/generated/a.py", ["src/generated/"]) == "ignored_file"
    assert classify_path("src/a.snap", ["*.snap"]) == "ignored_file"
    assert classify_path("src/app.py", ["src/generated/"]) is None


def test_secret_detection():
    assert contains_secret("key = 'AKIAIOSFODNN7EXAMPLE'")
    assert contains_secret("-----BEGIN RSA PRIVATE KEY-----")
    assert not contains_secret("print('hello')")
