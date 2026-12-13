#!/usr/bin/env python3
"""YOMIX Extension Market publisher bot for a Render Web Service.

Secrets are read only from the host environment. This bot uses Telegram long polling,
serves /health for Render/UptimeRobot, runs the curated builder every N days, and lets
the configured Telegram admin request /update or /status.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
ADMIN_ID = os.environ.get("TELEGRAM_ADMIN_ID", "").strip()
DATA_REPOSITORY = os.environ.get("DATA_REPOSITORY", "FX-SIF4T/YOMIX-EXTENSIONS").strip()
GITHUB_WRITE_TOKEN = os.environ.get("YOMIX_GITHUB_TOKEN", "").strip()
UPDATE_INTERVAL_DAYS = max(1, int(os.environ.get("UPDATE_INTERVAL_DAYS", "3")))
UPDATE_INTERVAL = timedelta(days=UPDATE_INTERVAL_DAYS)
RAW_INDEX_URL = f"https://raw.githubusercontent.com/{DATA_REPOSITORY}/extensions/index.json"
BUILD_LOCK = threading.Lock()
LOG = logging.getLogger("yomix-market-bot")
logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(message)s")


def telegram_call(method: str, payload: dict[str, Any]) -> dict[str, Any]:
    url = f"https://api.telegram.org/bot{TOKEN}/{method}"
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=40) as response:
            result = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        # Never log the request URL: Telegram bot URLs contain the bot token.
        raise RuntimeError(f"Telegram API request failed (HTTP {exc.code})") from None
    except Exception as exc:
        # Do not log the request URL: Telegram bot URLs contain the bot token.
        raise RuntimeError(f"Telegram API request failed ({type(exc).__name__})") from None
    if not result.get("ok"):
        raise RuntimeError("Telegram API returned an error")
    return result


def send_message(chat_id: int | str, text: str) -> None:
    try:
        telegram_call("sendMessage", {"chat_id": chat_id, "text": text})
    except Exception as exc:
        LOG.warning("Could not send Telegram reply: %s", exc)


def published_index() -> dict[str, Any] | None:
    req = urllib.request.Request(RAW_INDEX_URL, headers={"User-Agent": "YOMIX-market-bot/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            value = json.loads(response.read().decode("utf-8"))
        return value if isinstance(value, dict) else None
    except Exception:
        return None


def generated_at(index: dict[str, Any] | None) -> datetime | None:
    value = index.get("generated") if index else None
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def is_update_due() -> bool:
    generated = generated_at(published_index())
    return generated is None or datetime.now(timezone.utc) - generated >= UPDATE_INTERVAL


def clean_child_env() -> dict[str, str]:
    env = os.environ.copy()
    for key in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_ADMIN_ID", "YOMIX_GITHUB_TOKEN", "GITHUB_TOKEN"):
        env.pop(key, None)
    env.update({
        "DATA_REPOSITORY": DATA_REPOSITORY,
        "CURATED_ONLY": "0",
        "COMMUNITY": "0",
        "DISCOVERY": "0",
        "CODE_SEARCH": "0",
    })
    return env


def run_command(args: list[str], *, cwd: Path, env: dict[str, str], timeout: int = 1800) -> str:
    result = subprocess.run(args, cwd=cwd, env=env, text=True, capture_output=True, timeout=timeout)
    if result.returncode != 0:
        details = (result.stderr or result.stdout or "no details").strip().splitlines()
        tail = "\n".join(details[-8:])
        LOG.error("Command failed (%s): %s", args[0], tail)
        raise RuntimeError(f"{Path(args[0]).name} failed (exit {result.returncode})")
    if result.stdout.strip():
        LOG.info("%s", result.stdout.strip().splitlines()[-1])
    return result.stdout


def publish_market() -> dict[str, Any]:
    if not GITHUB_WRITE_TOKEN:
        raise RuntimeError("Render secret YOMIX_GITHUB_TOKEN is missing")
    if not shutil.which("git"):
        raise RuntimeError("git is not available in the service runtime")

    base_env = clean_child_env()
    with tempfile.TemporaryDirectory(prefix="yomix-market-") as temp_name:
        temp = Path(temp_name)
        out = temp / "out"
        run_command(["bash", ".github/scripts/open-data-branch.sh", "extensions", str(out)], cwd=ROOT, env=base_env)
        run_command(["python3", ".github/scripts/build_extension_market.py", str(out)], cwd=ROOT, env=base_env)

        index_path = out / "index.json"
        index = json.loads(index_path.read_text(encoding="utf-8"))
        if not isinstance(index, dict) or not isinstance(index.get("extensions"), list) or not index["extensions"]:
            raise RuntimeError("Builder produced no installable extensions; refusing to publish")
        if not isinstance(index.get("repositories"), list) or not index["repositories"]:
            raise RuntimeError("Builder produced no repositories; refusing to publish")
        if index.get("repo") != DATA_REPOSITORY or index.get("branch") != "extensions":
            raise RuntimeError("Builder output targets an unexpected repository or branch; refusing to publish")

        previous = published_index()
        if previous:
            old_extensions = previous.get("extensions", [])
            old_repositories = previous.get("repositories", [])
            if len(index["extensions"]) < max(1, len(old_extensions) // 2):
                raise RuntimeError("Catalog lost more than half its previous entries; refusing to publish")
            if len(index["repositories"]) < max(1, len(old_repositories) // 2):
                raise RuntimeError("Catalog lost more than half its previous repositories; refusing to publish")

        (out / "README.md").write_text(
            "# YOMIX Extension Market (auto-generated)\n\n"
            "Built from the YOMIX hybrid source allowlist. Licensed curated packages are mirrored "
            "with source license texts under `licenses/`; other packages remain at publisher URLs. "
            "`index.json` is the catalog consumed by YOMIX. Do not edit by hand.\n",
            encoding="utf-8",
        )
        git_dir = out / ".git"
        if git_dir.exists():
            shutil.rmtree(git_dir)

        # Git receives credentials only for the push subprocess, not in a URL or command argument.
        askpass = temp / "git-askpass.sh"
        askpass.write_text(
            "#!/bin/sh\n"
            "case \"${1-}\" in\n"
            "  *Username*) printf '%s\\n' 'x-access-token' ;;\n"
            "  *) printf '%s\\n' \"$YOMIX_GITHUB_TOKEN\" ;;\n"
            "esac\n",
            encoding="utf-8",
        )
        askpass.chmod(0o700)
        git_env = clean_child_env()
        git_env.update({
            "YOMIX_GITHUB_TOKEN": GITHUB_WRITE_TOKEN,
            "GIT_ASKPASS": str(askpass),
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "credential.helper",
            "GIT_CONFIG_VALUE_0": "",
        })
        run_command(["git", "init", "-q", "-b", "extensions"], cwd=out, env=git_env)
        run_command(["git", "config", "user.name", "YOMIX Extension Market Publisher"], cwd=out, env=git_env)
        run_command(["git", "config", "user.email", "fx-sif4t@users.noreply.github.com"], cwd=out, env=git_env)
        run_command(["git", "add", "-A"], cwd=out, env=git_env)
        run_command(["git", "commit", "-q", "-m", f"extensions: index {datetime.now(timezone.utc):%Y-%m-%dT%H:%MZ}"], cwd=out, env=git_env)
        remote = f"https://github.com/{DATA_REPOSITORY}.git"
        run_command(["git", "push", "-q", "-f", remote, "extensions:extensions"], cwd=out, env=git_env)
        return index


def launch_update(chat_id: int | str, *, automatic: bool = False) -> bool:
    if not BUILD_LOCK.acquire(blocking=False):
        if not automatic:
            send_message(chat_id, "একটি update ইতিমধ্যে চলছে। শেষ হলে /status দিয়ে দেখো।")
        return False

    def worker() -> None:
        try:
            send_message(chat_id, "YOMIX Extension Market update শুরু হয়েছে।")
            index = publish_market()
            extensions = index.get("extensions", [])
            unique = sum(1 for item in extensions if item.get("primary"))
            send_message(
                chat_id,
                f"Update সফল। Repository: {len(index.get('repositories', []))}.\n"
                f"Extension entries: {len(extensions)} (unique: {unique}).\n"
                f"Generated: {index.get('generated', 'unknown')}",
            )
        except Exception as exc:
            LOG.exception("Market update failed")
            send_message(chat_id, f"Update ব্যর্থ হয়েছে: {exc}. Render logs দেখো।")
        finally:
            BUILD_LOCK.release()

    threading.Thread(target=worker, name="market-publisher", daemon=True).start()
    return True


def format_status() -> str:
    index = published_index()
    generated = generated_at(index)
    if generated is None:
        last_line = "সর্বশেষ index পড়া যায়নি; schedule চালু হলে প্রথম build হবে।"
    else:
        next_run = generated + UPDATE_INTERVAL
        extensions = index.get("extensions", [])
        unique = sum(1 for item in extensions if item.get("primary"))
        last_line = (
            f"সর্বশেষ publish: {generated:%Y-%m-%d %H:%M UTC}\n"
            f"পরবর্তী auto-check: {next_run:%Y-%m-%d %H:%M UTC}\n"
            f"তালিকায় repository: {len(index.get('repositories', []))}\n"
            f"Extension entries: {len(extensions)} (unique: {unique})"
        )
    running = "চলছে" if BUILD_LOCK.locked() else "চলছে না"
    return f"YOMIX publisher status\nBuild: {running}\n{last_line}"


def handle_update(update: dict[str, Any]) -> None:
    message = update.get("message") or {}
    sender = message.get("from") or {}
    chat = message.get("chat") or {}
    chat_id = chat.get("id")
    text = str(message.get("text") or "").strip()
    if not chat_id or str(sender.get("id", "")) != ADMIN_ID or chat.get("type") != "private":
        return
    if not text.startswith("/"):
        return
    command = text.split()[0].split("@", 1)[0].lower()
    if command in ("/start", "/help"):
        send_message(chat_id, "YOMIX publisher ready.\n/update — এখনই index refresh\n/status — build ও index status")
    elif command == "/status":
        send_message(chat_id, format_status())
    elif command == "/update":
        if not launch_update(chat_id):
            return
    else:
        send_message(chat_id, "Commands: /update, /status")


def telegram_loop() -> None:
    offset: int | None = None
    try:
        backlog = telegram_call("getUpdates", {"timeout": 0, "allowed_updates": ["message"]}).get("result", [])
        if backlog:
            offset = max(int(item["update_id"]) for item in backlog) + 1
    except Exception as exc:
        LOG.warning("Could not clear old Telegram updates: %s", exc)
    while True:
        try:
            payload: dict[str, Any] = {"timeout": 25, "allowed_updates": ["message"]}
            if offset is not None:
                payload["offset"] = offset
            updates = telegram_call("getUpdates", payload).get("result", [])
            for item in updates:
                offset = int(item["update_id"]) + 1
                handle_update(item)
        except Exception as exc:
            LOG.warning("Telegram polling retry: %s", exc)
            time.sleep(5)


def scheduler_loop() -> None:
    last_failed_or_started = 0.0
    while True:
        try:
            if not BUILD_LOCK.locked() and time.time() - last_failed_or_started >= 3600 and is_update_due():
                last_failed_or_started = time.time()
                launch_update(ADMIN_ID, automatic=True)
        except Exception:
            LOG.exception("Scheduler check failed")
        time.sleep(60)


class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        if self.path not in ("/", "/health"):
            self.send_error(404)
            return
        body = json.dumps({"ok": True, "service": "yomix-market-bot"}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        LOG.info("HTTP health check")


def main() -> None:
    if not TOKEN or not ADMIN_ID or not GITHUB_WRITE_TOKEN:
        raise SystemExit("Set TELEGRAM_BOT_TOKEN, TELEGRAM_ADMIN_ID, and YOMIX_GITHUB_TOKEN in Render secrets")
    if not ADMIN_ID.isdigit():
        raise SystemExit("TELEGRAM_ADMIN_ID must be a numeric Telegram user ID")
    if "/" not in DATA_REPOSITORY:
        raise SystemExit("DATA_REPOSITORY must be owner/repository")

    threading.Thread(target=telegram_loop, name="telegram-poller", daemon=True).start()
    threading.Thread(target=scheduler_loop, name="market-scheduler", daemon=True).start()
    port = int(os.environ.get("PORT", "10000"))
    server = ThreadingHTTPServer(("0.0.0.0", port), HealthHandler)
    LOG.info("YOMIX bot web service listening on port %s", port)
    server.serve_forever()


if __name__ == "__main__":
    main()
