"""The Home Assistant app passes settings in /data/options.json; check they're picked up."""
import json, os, subprocess, sys, tempfile
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parent.parent


def test_options_json_becomes_settings():
    d = Path(tempfile.mkdtemp())
    (d / "options.json").write_text(json.dumps({
        "tracker_base_url": "https://flights.example.com", "admin_emails": "me@example.com, mom@example.com",
        "seats_aero_api_key": "abc", "serpapi_api_key": "", "check_interval_minutes": 30}))
    code = ("from tracker import config as c; print(c.BASE_URL, c.ADMIN_EMAILS, c.SEATS_AERO_API_KEY, "
            "c.SERPAPI_API_KEY == '', c.CHECK_INTERVAL_MINUTES, c.DB_PATH, len(c.SECRET_KEY))")
    env = {k: v for k, v in os.environ.items() if k not in ("TRACKER_DB", "SECRET_KEY", "TRACKER_BASE_URL", "CHECK_INTERVAL_MINUTES", "ADMIN_EMAILS")}
    env["HA_OPTIONS_FILE"] = str(d / "options.json")
    run = lambda: subprocess.run([sys.executable, "-c", code], cwd=ROOT / "flight_tracker", env=env,
                                 capture_output=True, text=True, check=True).stdout
    out = run()
    assert "https://flights.example.com ['me@example.com', 'mom@example.com'] abc True 30" in out
    assert str(d / "tracker.db") in out and out.strip().endswith("64")
    key = (d / "secret_key").read_text()
    run()
    assert (d / "secret_key").read_text() == key  # stable across restarts


def test_app_manifest_is_valid():
    cfg = yaml.safe_load((ROOT / "flight_tracker" / "config.yaml").read_text())
    for k in ("name", "version", "slug", "description", "arch"):
        assert cfg[k]
    assert set(cfg["options"]) <= set(cfg["schema"])
    assert "8000/tcp" in cfg["ports"]
    assert (ROOT / "repository.yaml").exists() and (ROOT / "flight_tracker" / "Dockerfile").exists()
