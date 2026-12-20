"""Start the local model, reaction API and optionally the game or experiment."""

import argparse
import os
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

import httpx

from evaluate import evaluate


ROOT = Path(__file__).resolve().parents[1]
MODEL_PORT = 17745
API_PORT = 8060


def wait_for_server(process, url, client, log_path):
    for _ in range(180):
        if process.poll() is not None:
            break
        try:
            if client.get(url).status_code == 200:
                return
        except httpx.RequestError:
            pass
        time.sleep(0.5)
    raise RuntimeError(f"Сервис не запустился. Журнал: {log_path}")


def check_ports(*ports):
    for port in ports:
        with socket.socket() as sock:
            try:
                sock.bind(("127.0.0.1", port))
            except OSError as exc:
                raise RuntimeError(f"Порт {port} уже занят. Закройте предыдущий запуск.") from exc


def terminate(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(8)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def main(args):
    check_ports(MODEL_PORT, API_PORT)
    name = f"gemma-4-{args.model}-it-Q4_0.gguf"
    target = args.models / name
    draft = args.models / f"mtp-{name}"
    for file in (args.engine, target, draft):
        if not file.is_file():
            raise FileNotFoundError(file)
    profile = ["-c", "2048", "-b", "256", "-ub", "128", "--backend-sampling"]
    if args.model == "E2B":
        profile = ["-c", "4096", "-b", "512", "-ub", "256"]
    alias = f"gemma-4-{args.model.lower()}"
    command = [
        str(args.engine.resolve()), "-m", str(target.resolve()), "--alias", alias,
        "--device", "CUDA0", "-ngl", "all", "--fit", "off", *profile,
        "-t", "6", "--parallel", "1", "-fa", "on",
        "--spec-type", "draft-mtp", "--spec-draft-model", str(draft.resolve()),
        "--spec-draft-device", "CUDA0", "--spec-draft-ngl", "all", "--spec-draft-n-max", "2",
        "--reasoning", "off", "--cache-ram", "0", "--no-cache-prompt", "--no-ui",
        "--host", "127.0.0.1", "--port", str(MODEL_PORT),
    ]
    directory = Path(tempfile.mkdtemp(prefix="npc-reactions-"))
    model_url = f"http://127.0.0.1:{MODEL_PORT}"
    api_url = f"http://127.0.0.1:{API_PORT}"
    environment = {
        **os.environ, "NPC_MODEL_URL": f"{model_url}/v1", "NPC_MODEL": alias, "NPC_MODEL_API_KEY": "",
    }
    with ExitStack() as cleanup, httpx.Client(timeout=2, trust_env=False) as client:
        model_log = directory / "llama.log"
        model = subprocess.Popen(
            command, cwd=args.engine.resolve().parent,
            stdout=cleanup.enter_context(model_log.open("wb")), stderr=subprocess.STDOUT,
        )
        cleanup.callback(terminate, model)
        wait_for_server(model, f"{model_url}/health", client, model_log)
        api_log = directory / "api.log"
        api = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", str(API_PORT)],
            cwd=ROOT, env=environment, stdout=cleanup.enter_context(api_log.open("wb")),
            stderr=subprocess.STDOUT,
        )
        cleanup.callback(terminate, api)
        wait_for_server(api, f"{api_url}/health", client, api_log)
        print(f"API: {api_url}. Журналы: {directory}", flush=True)
        if args.output:
            evaluate(api_url, args.output, args.repeats)
        elif args.game:
            subprocess.run(
                [str(args.game.resolve()), *args.game_args],
                cwd=args.game.resolve().parent, check=True,
            )
        else:
            api.wait()


if __name__ == "__main__":
    default = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "NorthernArchive"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", type=Path, default=default / "llama-cuda" / "llama-server.exe")
    parser.add_argument("--models", type=Path, default=default)
    parser.add_argument("--model", choices=("E2B", "E4B"), default="E4B")
    task = parser.add_mutually_exclusive_group()
    task.add_argument("--game", type=Path)
    task.add_argument("--output", type=Path)
    parser.add_argument("--repeats", type=int, default=3, choices=range(1, 11))
    parser.add_argument("--game-args", nargs=argparse.REMAINDER, default=[])
    try:
        main(parser.parse_args())
    except KeyboardInterrupt:
        pass
