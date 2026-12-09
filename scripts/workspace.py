#!/usr/bin/env python3
"""Open and run the three independent coursework worktrees."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.parse import urlsplit

HOME = Path(__file__).resolve().parents[2]
TARGETS = {
    "api": ("api", "api", 3001),
    "teacher": ("teacher", "teacher-ui", 3002),
    "system": ("system", "institution", 3000),
}


def run(args, cwd=None, env=None, **kwargs):
    return subprocess.run(args, cwd=cwd, env=env, check=True, **kwargs)


def environment(folder):
    config = dict(os.environ)
    path = folder / ".env"
    if not path.is_file():
        raise RuntimeError(f"Сначала создайте {path} по .env.example")
    for line in path.read_text().splitlines():
        if line.strip() and not line.lstrip().startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            config[key.strip()] = value.strip().strip("\"'")
    return config


def database(action):
    data = HOME / ".runtime" / "postgres"
    if not (data / "PG_VERSION").is_file():
        raise RuntimeError("Локальный PostgreSQL не настроен: см. WORKSPACE.md")
    args = ["pg_ctl", "-D", str(data)]
    running = subprocess.run(args + ["status"], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL).returncode == 0
    if action == "status":
        print("PostgreSQL: " + ("работает на 127.0.0.1:55433" if running else "остановлен"))
    elif action == "start" and not running:
        run(args + ["-l", str(HOME / ".runtime" / "postgres.log"),
                    "-o", "-h 127.0.0.1 -p 55433 -k /tmp", "-w", "start"])
    elif action == "stop" and running:
        run(args + ["-m", "fast", "-w", "stop"])


def setup():
    labels = {"api": "API", "teacher": "Преподаватель", "system": "Учреждение"}
    colors = {"api": "#24415c", "teacher": "#275340", "system": "#533860"}
    for target, (directory, branch, _) in TARGETS.items():
        config = {
            "folders": [{"name": f"{labels[target]} · {branch}", "path": directory}],
            "settings": {
                "window.title": f"ПМ4 · {labels[target]} · {branch} — ${{activeEditorShort}}",
                "workbench.colorCustomizations": {"titleBar.activeBackground": colors[target]},
                "files.exclude": {"**/node_modules": True},
                "search.exclude": {"**/node_modules": True, "**/.runtime": True},
            },
            "tasks": {"version": "2.0.0", "tasks": [{
                "label": f"Запуск: {labels[target]}", "type": "process", "command": "python3",
                "args": ["${workspaceFolder}/scripts/workspace.py", "start", target],
                "problemMatcher": [],
            }]},
        }
        (HOME / f"{target}.code-workspace").write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n")
    overview = {"folders": [{"name": f"{labels[key]} · {branch}", "path": directory}
                            for key, (directory, branch, _) in TARGETS.items()],
                "settings": {"window.title": "Курсовая ПМ4 · все направления — ${activeEditorShort}",
                             "files.exclude": {"**/node_modules": True}}}
    (HOME / "coursework-pm4.code-workspace").write_text(json.dumps(overview, ensure_ascii=False, indent=2) + "\n")
    for name, target in [("project", "system/scripts/workspace.py"), ("README.md", "system/WORKSPACE.md")]:
        path = HOME / name
        if not path.exists() and not path.is_symlink():
            path.symlink_to(target)
    print(f"Рабочие пространства готовы: {HOME}")


def main():
    parser = argparse.ArgumentParser(description="Курсовая ПМ4: API, преподаватель, учреждение")
    parser.add_argument("command", nargs="?", default="status",
                        choices=["status", "open", "start", "test", "install", "setup",
                                 "db-start", "db-stop", "db-status"])
    parser.add_argument("target", nargs="?", choices=[*TARGETS, "all"], default="system")
    args = parser.parse_args()
    if args.command == "setup":
        setup()
        return
    if args.command.startswith("db-"):
        database(args.command.removeprefix("db-"))
        return
    if args.command == "status":
        for name, (directory, expected, port) in TARGETS.items():
            folder = HOME / directory
            branch = subprocess.check_output(["git", "branch", "--show-current"], cwd=folder, text=True).strip()
            dirty = subprocess.check_output(["git", "status", "--porcelain"], cwd=folder, text=True).strip()
            state = "есть изменения" if dirty else "чисто"
            print(f"{name:8} {branch:16} {state:16} http://127.0.0.1:{port}  {folder}")
            if branch != expected:
                raise RuntimeError(f"Ожидалась ветка {expected} в {folder}")
        return
    if args.command == "open":
        path = HOME / ("coursework-pm4.code-workspace" if args.target == "all" else
                       f"{args.target}.code-workspace")
        run(["code", "--new-window", str(path)])
        return
    targets = TARGETS if args.target == "all" else [args.target]
    if args.command == "start" and args.target == "all":
        raise RuntimeError("Запускайте каждое направление в отдельном терминале")
    for target in targets:
        directory, expected, port = TARGETS[target]
        folder = HOME / directory
        if args.command == "install":
            run(["npm", "ci"], cwd=folder)
            continue
        branch = subprocess.check_output(["git", "branch", "--show-current"], cwd=folder, text=True).strip()
        if branch != expected:
            raise RuntimeError(f"Ожидалась ветка {expected} в {folder}, сейчас {branch}")
        database("start")
        env = environment(folder)
        if args.command == "test":
            url = env.get("TEST_DATABASE_URL", "")
            if not url:
                raise RuntimeError(f"Задайте TEST_DATABASE_URL в {folder / '.env'}")
            if not urlsplit(url).path.rstrip("/").endswith("_test"):
                raise RuntimeError("Имя отдельной тестовой базы должно оканчиваться на _test")
            env["DATABASE_URL"] = url
            run(["npm", "run", "db:migrate"], cwd=folder, env=env)
            run(["npm", "test"], cwd=folder, env=env)
        elif args.command == "start":
            run(["npm", "run", "db:migrate"], cwd=folder, env=env)
            run(["npm", "start"], cwd=folder, env=env)


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, subprocess.CalledProcessError, OSError) as error:
        print(f"Ошибка: {error}", file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        sys.exit(130)
