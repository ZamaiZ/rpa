"""Linux/Docker portability: profile folder, pinned viewport, host allow-list, process kill."""

import json
import os
import subprocess
import sys
import time

import pytest
from fastapi.testclient import TestClient

from mega_rpa.adapters.mega import winocr
from mega_rpa.browser import profile
from mega_rpa.browser.session import BrowserSession, fixed_viewport
from mega_rpa.errors import BrowserAutomationError
from mega_rpa.ui.runner import Job, Runner, RunnerError
from mega_rpa.ui.server import create_app


# -- profile folder ------------------------------------------------------------
def test_profile_override_wins(tmp_path, monkeypatch):
    monkeypatch.setenv(profile.PROFILE_ENV, str(tmp_path))
    assert profile.orion_profile_directory() == tmp_path.resolve() / "Markinvest" / "OrionBrowserProfile"


def test_profile_rejects_relative_override(monkeypatch):
    monkeypatch.setenv(profile.PROFILE_ENV, "relative/dir")
    with pytest.raises(BrowserAutomationError, match="absoluto"):
        profile.orion_profile_directory()


@pytest.mark.skipif(os.name == "nt", reason="XDG fallback is the non-Windows branch")
def test_profile_uses_xdg_data_home_on_posix(tmp_path, monkeypatch):
    monkeypatch.delenv(profile.PROFILE_ENV, raising=False)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert profile.orion_profile_directory().parent.parent == tmp_path.resolve()


@pytest.mark.skipif(os.name != "nt", reason="LOCALAPPDATA is Windows only")
def test_profile_uses_localappdata_on_windows(tmp_path, monkeypatch):
    monkeypatch.delenv(profile.PROFILE_ENV, raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert profile.orion_profile_directory().parent.parent == tmp_path.resolve()


# -- browser session -----------------------------------------------------------
def test_viewport_unset_keeps_window_following_mode(monkeypatch):
    monkeypatch.delenv("MEGA_RPA_VIEWPORT", raising=False)
    monkeypatch.delenv("MEGA_RPA_CONTAINER", raising=False)
    session = BrowserSession(maximized=True)
    assert fixed_viewport() is None
    assert session._context_options()["no_viewport"] is True
    assert "--start-fullscreen" in session._launch_args()
    assert "--no-sandbox" not in session._launch_args()


def test_viewport_pinned_for_docker(monkeypatch):
    monkeypatch.setenv("MEGA_RPA_VIEWPORT", "1360x768")
    monkeypatch.setenv("MEGA_RPA_CONTAINER", "1")
    session = BrowserSession(maximized=True)
    options = session._context_options()
    assert options["viewport"] == {"width": 1360, "height": 768}
    assert options["device_scale_factor"] == 1
    assert "clipboard-read" in options["permissions"]
    args = session._launch_args()
    assert "--no-sandbox" in args and "--disable-dev-shm-usage" in args
    assert "--start-fullscreen" not in args and "--force-device-scale-factor=1" in args


def test_viewport_rejects_bad_format(monkeypatch):
    monkeypatch.setenv("MEGA_RPA_VIEWPORT", "grande")
    with pytest.raises(BrowserAutomationError):
        fixed_viewport()


# -- OCR engine ----------------------------------------------------------------
@pytest.mark.skipif(sys.platform == "win32", reason="winocr exists on Windows")
def test_windows_ocr_unavailable_off_windows():
    winocr._engine.cache_clear()
    assert winocr.available() is False


# -- host allow-list ------------------------------------------------------------
def _client(tmp_path, monkeypatch, base_url):
    (tmp_path / "config.local.json").write_text(
        json.dumps({"paths": {"data_dir": ".local"}, "orion": {"download_dir": "dl"}}), encoding="utf-8"
    )
    monkeypatch.chdir(tmp_path)
    return TestClient(create_app(tmp_path), base_url=base_url)


def test_foreign_host_blocked_by_default(tmp_path, monkeypatch):
    monkeypatch.delenv("MEGA_RPA_ALLOWED_HOSTS", raising=False)
    assert _client(tmp_path, monkeypatch, "http://robo.exemplo.com").get("/api/estado").status_code == 403


def test_allowed_host_from_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("MEGA_RPA_ALLOWED_HOSTS", "Robo.Exemplo.com")
    client = _client(tmp_path, monkeypatch, "http://robo.exemplo.com")
    assert client.get("/api/estado").status_code == 200
    blocked = client.post("/api/execucao/parar", headers={"origin": "https://outro.com"})
    assert blocked.status_code == 403


# -- process kill ---------------------------------------------------------------
def test_kill_ends_process_tree(tmp_path):
    runner = Runner(tmp_path, tmp_path)
    flags = {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)} if os.name == "nt" else {
        "start_new_session": True
    }
    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], **flags)
    try:
        runner.job = Job(action="worker", args=["worker"], started=time.time(), process=process)
        runner.kill()
        process.wait(timeout=10)
        assert process.returncode is not None
        with pytest.raises(RunnerError):
            runner.kill()
    finally:
        if process.poll() is None:
            process.kill()
