"""ClipDesk giriş noktası."""
from __future__ import annotations

import logging
import logging.handlers
import sys
import traceback


def _setup_logging() -> None:
    from . import paths
    handler = logging.handlers.RotatingFileHandler(paths.log_dir() / "clipdesk.log", maxBytes=512 * 1024,
                                                   backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    for f in paths.log_dir().glob("*"):
        paths.restrict_file(f)

    def excepthook(exc_type, exc, tb):
        # Yalnızca yığın izi yazılır; yerel değişkenler (pano içeriği olabilir) yazılmaz.
        logging.getLogger("clipdesk").error("Beklenmeyen hata:\n%s", "".join(traceback.format_exception(exc_type, exc, tb)))

    sys.excepthook = excepthook


def main() -> int:
    _setup_logging()
    from .app import run
    return run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
