"""Run one fixed workload inside an isolated process and database."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import time
import httpx
import anyio
from app.main import app
from .simulate import run


async def benchmark():
    # Limit SQLite contention in this small, CPU-limited benchmark container.
    anyio.to_thread.current_default_thread_limiter().total_tokens = 5
    path = Path(os.environ["REPORT_PATH"])
    last = 0

    def progress(created, delivered):
        nonlocal last
        if time.monotonic() - last < .5:
            return
        last = time.monotonic()
        tmp = path.with_suffix(".next")
        tmp.write_text(json.dumps(dict(created=created, delivered=delivered)))
        tmp.replace(path)

    args = argparse.Namespace(riders=100, orders=200, capacity=2, seconds=20,
                              trip_seconds=3, audit_db=True)
    async with app.router.lifespan_context(app):
        stats = await run(args, httpx.ASGITransport(app=app), progress)
    audit = stats["commit_audit"]
    print(json.dumps(dict(state="done", created=stats["created"], delivered=stats["delivered"],
                          duplicates=audit["duplicate_assignments"], seconds=stats["elapsed_s"],
                          overflows=audit["capacity_violations"])))


if __name__ == "__main__":
    asyncio.run(benchmark())
