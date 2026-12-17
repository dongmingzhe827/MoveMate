"""Run a private PostgreSQL cluster and MoveMate API without editing .env."""

import argparse
import hashlib
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
HOME = ROOT / ".movemate"
sys.path.insert(0, str(BACKEND))
from demo import prepare, show_accounts


def postgres_bin(explicit):
    candidates = []
    if explicit:
        candidates.append(explicit)
    else:
        initdb = shutil.which("initdb")
        if initdb:
            candidates.append(Path(initdb).parent)
        if os.name == "nt":
            import winreg
            try:
                key = r"SOFTWARE\PostgreSQL\Installations"
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as installs:
                    for index in range(winreg.QueryInfoKey(installs)[0]):
                        with winreg.OpenKey(installs, winreg.EnumKey(installs, index)) as entry:
                            base = winreg.QueryValueEx(entry, "Base Directory")[0]
                            candidates.append(Path(base) / "bin")
            except OSError:
                pass
            candidates.extend(Path(os.environ["ProgramFiles"]).glob("PostgreSQL/*/bin"))
        else:
            candidates.extend(Path("/usr/lib/postgresql").glob("*/bin"))
            for folder in ("/opt/homebrew/opt", "/usr/local/opt"):
                candidates.extend(Path(folder).glob("postgresql*/bin"))
    for folder in candidates:
        if all(shutil.which(tool, path=str(folder)) for tool in ("initdb", "pg_ctl", "psql")):
            return folder.resolve()
    raise SystemExit("未找到 PostgreSQL 服务端和 psql，请安装后用 --pg-bin 指定其 bin 目录。")


def python_executable(use_current):
    if use_current:
        return sys.executable
    env = HOME / "venv"
    exe = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    deps = BACKEND / "requirements.txt"
    version = hashlib.sha256(deps.read_bytes()).hexdigest()
    stamp = env / ".installed"
    if not exe.is_file():
        subprocess.run([sys.executable, "-m", "venv", env], check=True)
    if not stamp.exists() or stamp.read_text() != version:
        # Large package indexes may take longer than pip's default timeout.
        # These defaults apply only to this child process.
        pip_env = os.environ.copy()
        if "PIP_TIMEOUT" not in pip_env:
            pip_env.setdefault("PIP_DEFAULT_TIMEOUT", "65")
        pip_env.setdefault("PIP_RETRIES", "7")
        pip_env.setdefault("PIP_NO_CACHE_DIR", "1")
        pip_env.setdefault("PIP_DISABLE_PIP_VERSION_CHECK", "1")
        try:
            subprocess.run([exe, "-m", "pip", "install", "-r", deps], check=True, env=pip_env)
        except subprocess.CalledProcessError as exc:
            raise SystemExit(
                "依赖安装失败，请检查网络和 pip 镜像后重试。"
                "本次尚未启动数据库，详见 docs/postgresql.md。"
            ) from exc
        stamp.write_text(version)
    return exe


def run(args):
    if args.credentials:
        show_accounts(HOME)
        return
    if sys.version_info < (3, 11):
        raise SystemExit("请使用 Python 3.11 或更高版本，推荐 3.12。")
    folder = postgres_bin(args.pg_bin)
    marker = HOME / ".managed"
    data = HOME / "pgdata"
    if HOME.is_symlink() or data.is_symlink():
        raise SystemExit("为避免误用已有数据库，演示目录不能是符号链接。")
    if HOME.exists() and not marker.is_file():
        raise SystemExit(".movemate 目录已存在但不是本脚本创建的演示库。")
    HOME.mkdir(mode=0o700, exist_ok=True)
    marker.touch(exist_ok=True)
    if not (HOME / ".gitignore").exists():
        (HOME / ".gitignore").write_text("*\n", encoding="ascii")
    python = python_executable(args.use_current_python)
    prepare(HOME)
    bootstrap = HOME / "bootstrap"
    env = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
    env["PATH"] = str(folder) + os.pathsep + env.get("PATH", "")

    def pg(name, *arguments, **overrides):
        exe = folder / (name + ".exe" if os.name == "nt" else name)
        subprocess.run([exe, *arguments], check=True, env={**env, **overrides})

    if not (data / "PG_VERSION").exists():
        pg("initdb", "-D", data, "-U", "movemate_admin", "--locale=C", "-E", "UTF8",
           "--auth=scram-sha-256", "--pwfile", bootstrap / "admin.password")
        # Use TCP loopback only. System socket directories may require root.
        with (data / "postgresql.conf").open("a", encoding="ascii") as config:
            config.write("\nlisten_addresses = '127.0.0.1'\nunix_socket_directories = ''\n")

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = str(sock.getsockname()[1])

    pg("pg_ctl", "-D", data, "-o", "-p " + port, "-l", HOME / "postgres.log", "-w", "start")
    try:
        pg("psql", "-X", "-w", "-h", "127.0.0.1", "-p", port, "-U", "movemate_admin",
           "-d", "postgres", "-v", "ON_ERROR_STOP=1", "-f", bootstrap / "01-movemate.sql",
           PGPASSWORD=(bootstrap / "admin.password").read_text().strip())
        print("查看账号请另开终端执行 python tools/start_postgres.py --credentials", flush=True)
        child = dict(env, MOVEMATE_DEMO_HOME=str(HOME), MOVEMATE_DEMO_PORT=port)
        subprocess.run([python, BACKEND / "demo.py", "check" if args.check else "serve"],
                       env=child, check=True)
    finally:
        pg("pg_ctl", "-D", data, "-m", "fast", "-w", "stop")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pg-bin", type=Path, help="PostgreSQL bin directory")
    parser.add_argument("--use-current-python", action="store_true", help="Skip venv and pip")
    parser.add_argument("--check", action="store_true", help="Check database setup, then stop")
    parser.add_argument("--credentials", action="store_true", help="Show local demo logins")
    try:
        run(parser.parse_args())
    except KeyboardInterrupt:
        pass
    except subprocess.CalledProcessError as exc:
        raise SystemExit(f"{Path(exc.cmd[0]).name} 执行失败，请检查上方提示及 .movemate/postgres.log。")
