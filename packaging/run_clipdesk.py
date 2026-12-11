"""PyInstaller giriş noktası (paket içi göreli içe aktarımlar için ayrı dosya)."""
import sys

from clipdesk.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
