import logging

from videovietdub.runtime.paths import vc_runtime_dir

# msvcp140 needs vcruntime140, so the base names come first.
RUNTIME_DLLS = (
    "vcruntime140.dll",
    "vcruntime140_1.dll",
    "msvcp140.dll",
    "msvcp140_1.dll",
    "msvcp140_2.dll",
    "msvcp140_atomic_wait.dll",
    "msvcp140_codecvt_ids.dll",
    "concrt140.dll",
)
_runtime_dlls = None
LOG = logging.getLogger(__name__)


def use_bundled_vc_runtime():
    """Load the Visual C++ runtime shipped next to the app before any native package imports.

    Resolved by name, Windows hands packages whatever msvcp140.dll System32 carries, and the
    14.32 build crashes onnxruntime with 0xC0000005. A DLL loaded by absolute path answers every
    later request for its name, so the bundled build wins on every machine. Keep the references.
    """
    global _runtime_dlls
    if _runtime_dlls is not None or not vc_runtime_dir().is_dir():
        return
    import ctypes

    _runtime_dlls = []
    for name in RUNTIME_DLLS:
        path = vc_runtime_dir() / name
        if not path.is_file():
            continue
        try:
            # DLL_LOAD_DIR | DEFAULT_DIRS: the bundled folder also serves each DLL's own dependencies.
            _runtime_dlls.append(ctypes.WinDLL(str(path), winmode=0x00000100 | 0x00001000))
        except OSError:
            LOG.warning("Could not load %s", path)
