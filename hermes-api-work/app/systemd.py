"""Wrappers asyncio autour de systemctl et journalctl."""
import asyncio
import subprocess

from . import config


async def run(*cmd: str, timeout: float | None = None,
              check: bool = True) -> str:
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await asyncio.wait_for(
            proc.communicate(), timeout=timeout
        )
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        raise TimeoutError(f"{cmd[0]} timeout après {timeout}s")

    if check and proc.returncode != 0:
        raise RuntimeError(
            f"{' '.join(cmd[:3])} échoué (rc={proc.returncode}): "
            f"{stderr.decode(errors='replace')[:500]}"
        )
    return stdout.decode(errors="replace")


async def list_running_ors() -> list[str]:
    try:
        out = await run(
            config.SYSTEMCTL, "list-units", "--type=service",
            "--state=running", "--plain", "--no-legend", "ors@*",
        )
    except RuntimeError:
        return []
    result = []
    for line in out.splitlines():
        parts = line.split()
        if parts and parts[0].startswith("ors@") and parts[0].endswith(".service"):
            result.append(parts[0][4:-8])
    return result


async def is_running(dataset_id: str) -> bool:
    try:
        out = await run(
            config.SYSTEMCTL, "is-active", f"ors@{dataset_id}.service",
            check=False,
        )
        return out.strip() == "active"
    except Exception:
        return False


async def is_failed(dataset_id: str) -> bool:
    """True si l'unité ors@{id}.service est en état failed."""
    try:
        out = await run(
            config.SYSTEMCTL, "is-failed", f"ors@{dataset_id}.service",
            check=False,
        )
        return out.strip() == "failed"
    except Exception:
        return False


async def start(dataset_id: str) -> None:
    await run("sudo", config.SYSTEMCTL, "start", f"ors@{dataset_id}.service")


async def stop(dataset_id: str) -> None:
    await run("sudo", config.SYSTEMCTL, "stop", f"ors@{dataset_id}.service")


async def stop_all_ors() -> None:
    for inst in await list_running_ors():
        await stop(inst)


def log_tail(dataset_id: str, lines: int = config.LOG_TAIL_LINES) -> str:
    """Concatène le log contrôleur + la fin du journal ORS."""
    parts: list[str] = []

    log_file = config.LOGS_DIR / f"{dataset_id}.log"
    if log_file.exists():
        try:
            with open(log_file) as f:
                all_lines = f.readlines()
            parts.append(f"--- controller log ({log_file.name}) ---")
            parts.append("".join(all_lines[-lines:]))
        except Exception as e:
            parts.append(f"(controller log unavailable: {e})")

    try:
        out = subprocess.run(
            [config.JOURNALCTL, "-u", f"ors@{dataset_id}.service",
             "-n", str(lines), "--no-pager"],
            capture_output=True, text=True, timeout=5,
        )
        parts.append(f"--- ORS journal (ors@{dataset_id}) ---")
        parts.append(out.stdout[-4000:])
    except Exception as e:
        parts.append(f"(journal unavailable: {e})")

    return "\n".join(parts)
