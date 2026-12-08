"""Server-side test profiles and local state."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROFILES = {
    ("smoke", "qa"): ("qa-smoke", 600),
    ("smoke", "production"): ("ops-smoke", 150),
    ("regression", "qa"): ("regression", 2100),
}


def state_dir() -> Path:
    path = Path(os.environ.get("DCO_TEST_STATE_DIR", Path.home() / ".local/state/dco-playwright")).resolve()
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.stat().st_uid != os.getuid() or path.stat().st_mode & 0o077:
        raise ValueError("Test state directory must be owned by the runner and private (0700).")
    return path


def browser_env() -> dict[str, str]:
    names = {
        "PATH", "HOME", "LANG", "LC_ALL", "XDG_RUNTIME_DIR", "DOCKER_HOST", "DOCKER_CONFIG",
        "DOCKER_CONTEXT", "SSH_AUTH_SOCK", "DCO_SMOKE_ENV_FILE", "DCO_TEST_QA_PORT",
        "DCO_TEST_QA_NETWORKS",
    }
    return {key: value for key, value in os.environ.items() if key in names}
