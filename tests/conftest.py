import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("CLIPDESK_NO_KEYSTORE", "1")   # testler gerçek anahtar deposuna dokunmaz
os.environ.setdefault("CLIPDESK_DATA_DIR", tempfile.mkdtemp(prefix="clipdesk-test-"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def pytest_sessionfinish(session, exitstatus):
    """CI'da (Windows ve macOS) Qt nesneleri Python kapanırken temizlenince süreç çökebiliyor;
    testler bittikten sonra pytest'in kendi sonucuyla doğrudan çık."""
    import os
    import sys
    if sys.platform == "win32" or os.environ.get("CI"):
        sys.stdout.flush()
        sys.stderr.flush()
        session.config._clipdesk_exit = int(exitstatus)


def pytest_unconfigure(config):
    import sys
    code = getattr(config, "_clipdesk_exit", None)
    if code is not None:
        import os
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(code)
