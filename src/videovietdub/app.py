"""Application entry point: ``python -m videovietdub [window offset]``.

The bundled Visual C++ runtime must be in memory before PySide6 or any other native package loads, so the
first two statements run before every other import.
"""

from videovietdub.runtime import use_bundled_vc_runtime

use_bundled_vc_runtime()

import logging  # noqa: E402
import os  # noqa: E402
import sys  # noqa: E402

from videovietdub.runtime import data_dir, setup_logging  # noqa: E402
from videovietdub.runtime.paths import model_storage  # noqa: E402

LOG = logging.getLogger(__name__)


def prepare_streams():
    """pythonw has no console: send stderr and Qt messages to app.log so tracebacks are never lost."""
    if sys.stderr is None:
        sys.stderr = open(data_dir() / "stderr.log", "a", encoding="utf-8", buffering=1)
    if sys.stdout is None:
        sys.stdout = open(data_dir() / "stdout.log", "a", encoding="utf-8", buffering=1)


def install_qt_message_handler():
    from PySide6.QtCore import qInstallMessageHandler

    qt_log = logging.getLogger("qt")

    def handler(kind, _context, message):
        qt_log.info("[%s] %s", kind.name, message)

    qInstallMessageHandler(handler)


def main():
    offset = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 0
    setup_logging(data_dir() / "app.log")
    prepare_streams()
    model_storage()
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

    from PySide6.QtWidgets import QApplication

    from videovietdub.ui import branding, theme
    from videovietdub.ui.mainwindow import MainWindow
    from videovietdub.ui.studio import Studio

    branding.set_app_user_model_id()
    install_qt_message_handler()
    application = QApplication(sys.argv)
    application.setApplicationName(branding.APP_NAME)
    application.setApplicationDisplayName(branding.APP_NAME)
    application.setOrganizationName("VideoVietDub")
    application.setWindowIcon(branding.app_icon())
    theme.apply_theme(application)
    window = MainWindow(offset)
    window.setWindowIcon(branding.app_icon())
    Studio(window)
    window.show()
    return application.exec()


if __name__ == "__main__":
    sys.exit(main())
