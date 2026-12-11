"""Submit one queued job. A worker has to be online before it can run."""

import os
import sys

from atlas.sdk import Client


def main() -> None:
    endpoint = os.environ.get("ATLAS_ENDPOINT", "http://127.0.0.1:8840")
    key = os.environ.get("ATLAS_API_KEY", "")
    if not key:
        sys.exit("Set ATLAS_API_KEY to an admin token. The example does not embed one.")
    script = sys.stdin.read() if not sys.stdin.isatty() else "print('hello from atlas')\n"
    job = Client(endpoint, key).submit(sys.argv[1] if len(sys.argv) > 1 else "example", script)
    print(job["id"], job["status"])


if __name__ == "__main__":
    main()
