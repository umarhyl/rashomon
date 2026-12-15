import os
import sys
from pathlib import Path

from services.poller_azactivity import pull


if __name__ == "__main__":
    pull(Path(sys.argv[1]), os.environ["RRB_CONTAINER_ID"], os.getenv("RRB_WORKSPACE_ID"),
         os.getenv("RRB_DIAGNOSTIC_ACCOUNT"))
