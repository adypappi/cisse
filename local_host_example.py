"""Practical local host usage example for CISSE v1.0.0.

Inspects local host metadata using strictly the Python standard library,
serializes it to CISSE v1.0.0, compares payload size against JSON, and
parses it back under a strict SecurityPolicy.
"""

from __future__ import annotations

from datetime import datetime
import json
import os
import platform
import shutil
import socket
from pathlib import Path

from cisse_python_ref_implementation_v1_0_0 import (
    SecurityPolicy,
    dumps,
    loads_bytes,
    to_hocon,
)


def readMemTotalMb() -> int:
    meminfo = Path("/proc/meminfo")
    if meminfo.exists():
        for line in meminfo.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("MemTotal:"):
                kb = int(line.split()[1])
                return kb // 1024
    return 0


def collectLocalHostSnapshot() -> dict:
    disk = shutil.disk_usage("/")
    now = datetime.now().astimezone()
    return {
        "hostname": socket.gethostname(),
        "os_system": platform.system(),
        "os_release": platform.release(),
        "architecture": platform.machine(),
        "python_version": platform.python_version(),
        "cpu_count": os.cpu_count() or 1,
        "mem_total_mb": readMemTotalMb(),
        "root_disk_free_gb": round(disk.free / (1024 ** 3), 2),
        "captured_at": now,
        "http_proxy": os.environ.get("HTTP_PROXY") or None,
        "local_endpoints": ["127.0.0.1", "::1"],
    }


def main() -> None:
    snapshot = collectLocalHostSnapshot()

    # 1. Serialize local host snapshot into CISSE v1.0.0
    cisseDoc = dumps(snapshot, entityName="LocalHostSnapshot", indent=2, separator="|")
    print("=== Generated CISSE v1.0.0 Document ===")
    print(cisseDoc)

    # 2. Size comparison against JSON
    jsonSnapshot = {
        **snapshot,
        "captured_at": snapshot["captured_at"].isoformat(timespec="seconds"),
    }
    jsonCompact = json.dumps({"LocalHostSnapshot": jsonSnapshot}, separators=(",", ":"))
    jsonPretty = json.dumps({"LocalHostSnapshot": jsonSnapshot}, indent=2)
    cisseCompact = dumps(snapshot, entityName="LocalHostSnapshot", indent=0, separator="|")

    print("\n=== Byte Size Comparison ===")
    print(f"CISSE (compact): {len(cisseCompact.encode('utf-8'))} bytes")
    print(f"JSON  (compact): {len(jsonCompact.encode('utf-8'))} bytes")
    print(f"CISSE (pretty) : {len(cisseDoc.encode('utf-8'))} bytes")
    print(f"JSON  (pretty) : {len(jsonPretty.encode('utf-8'))} bytes")
    hoconDoc = to_hocon(snapshot)
    print(f"HOCON (pretty) : {len(hoconDoc.encode('utf-8'))} bytes")

    # 3. Parse back safely from raw UTF-8 bytes under a strict SecurityPolicy
    strictPolicy = SecurityPolicy(
        maxBytes=64 * 1024,
        maxDepth=16,
        maxItems=500,
        maxStringBytes=4096,
        maxExpandedNodes=1000,
        allowDuplicateKeys=False,
        allowForwardRefs=False,
    )
    parsed = loads_bytes(cisseDoc.encode("utf-8"), policy=strictPolicy)
    print("\n=== Round-Trip Parsed Output ===")
    print(json.dumps(parsed, indent=2))


if __name__ == "__main__":
    main()
