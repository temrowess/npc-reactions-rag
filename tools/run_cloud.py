"""Run the same experiment against DeepSeek V4.1 Flash 1214 via RouterAI."""

import argparse
import getpass
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import httpx

from evaluate import evaluate
from router_login import key_path, sign_in
from run_local import API_PORT, ROOT, check_ports, terminate, wait_for_server

sys.path.insert(0, str(ROOT))
from backend.reactions import DEEPSEEK, ROUTER_URL


def get_key():
    key = os.environ.get("ROUTERAI_API_KEY")
    if key:
        return key
    # Optional, Windows-only login created by the owner for this application.
    if os.name == "nt" and key_path().is_file():
        command = (
            "$ErrorActionPreference='Stop'; "
            "$file=Join-Path $env:LOCALAPPDATA 'NorthernArchive\\routerai-user.dpapi'; "
            "$secret=Get-Content -LiteralPath $file -Raw | ConvertTo-SecureString; "
            "[Console]::Write(([System.Net.NetworkCredential]::new('', $secret)).Password)"
        )
        return subprocess.check_output(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
            creationflags=subprocess.CREATE_NO_WINDOW,
        ).decode("ascii")
    return getpass.getpass("RouterAI API key: ")


def main(args):
    if args.login:
        return sign_in()
    if args.resume and not args.output:
        raise ValueError("--resume требует --output")
    if args.output and args.output.exists() and not args.resume:
        raise FileExistsError("Выберите новое имя CSV.")
    if args.game and not args.game.is_file():
        raise FileNotFoundError(args.game)
    check_ports(API_PORT)
    key = get_key()
    if not key.strip():
        raise ValueError("Требуется ключ RouterAI")
    env = dict(os.environ)
    env.pop("ROUTERAI_API_KEY", None)
    env.update(NPC_MODEL_URL=ROUTER_URL, NPC_MODEL=DEEPSEEK, NPC_MODEL_API_KEY=key.strip(),
               LANGSMITH_TRACING="false", LANGCHAIN_TRACING_V2="false")
    url = f"http://127.0.0.1:{API_PORT}"
    log_path = Path(tempfile.mkdtemp(prefix="npc-cloud-")) / "api.log"
    with log_path.open("wb") as log, httpx.Client(timeout=60, trust_env=False) as client:
        service = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1",
             "--port", str(API_PORT)], cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT,
        )
        try:
            wait_for_server(service, url + "/health", client, log_path)
            if client.get(url + "/health").json()["model"] != DEEPSEEK:
                raise RuntimeError("Неверная модель")
            if args.game:
                game_env = os.environ.copy()
                game_env.pop("ROUTERAI_API_KEY", None)
                game_env.pop("NPC_MODEL_API_KEY", None)
                game = args.game.resolve()
                subprocess.run([str(game), *args.game_args], cwd=game.parent, check=True, env=game_env)
            elif args.probe:
                response = client.post(url + "/v1/reactions", json={
                    "scene_id": "archive", "mode": "rag", "history": ["helped"],
                })
                response.raise_for_status()
                print(response.json())
            else:
                evaluate(url, args.output, args.repeats, resume=args.resume)
        finally:
            terminate(service)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    task = parser.add_mutually_exclusive_group(required=True)
    task.add_argument("--login", action="store_true", help="Войти в RouterAI через браузер в Windows")
    task.add_argument("--output", type=Path)
    task.add_argument("--game", type=Path, help="Игра с оплатой запросов через RouterAI")
    task.add_argument("--probe", action="store_true", help="Один платный запрос")
    parser.add_argument("--resume", action="store_true", help="Продолжить прерванную серию в том же CSV")
    parser.add_argument("--repeats", type=int, choices=range(1, 4), default=3)
    parser.add_argument("--game-args", nargs=argparse.REMAINDER, default=[])
    main(parser.parse_args())
