"""Build the app's Python environment from the wheelhouse shipped in the installer.

Runs on the target PC with the bundled base interpreter:
    python.exe -I -X utf8 setup_offline.py --app "<app dir>" --data "<data dir>"
Everything is logged to <data dir>\\setup-offline.log; the exit code tells Inno Setup whether it worked.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import os
import subprocess
import sys
from pathlib import Path

PROBE = """
import os, subprocess, sys, tkinter
sys.path.insert(0, os.environ['LONGTIENGVIET_APP'])
import runtime
runtime.use_bundled_vc_runtime()
try:
    import av, ctranslate2, onnxruntime, faster_whisper, sentencepiece, edge_tts, imageio_ffmpeg, piper, yt_dlp
    import translategemma, ui_layout
except (ImportError, OSError) as error:
    if 'DLL load failed' not in str(error) and getattr(error, 'winerror', None) not in (126, 127):
        raise
    print(error, file=sys.stderr)
    sys.exit(42)
root = tkinter.Tk()
root.withdraw()
root.destroy()
subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), '-version'], stdout=subprocess.DEVNULL, check=True)
print('Python', sys.version.split()[0], '| Tk, FFmpeg, and native packages OK')
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--app", required=True, help="folder holding the application, python\\ and wheels\\")
    parser.add_argument("--data", required=True, help="per-user data folder that receives venv\\")
    options = parser.parse_args()
    app, data = Path(options.app).resolve(), Path(options.data).resolve()
    data.mkdir(parents=True, exist_ok=True)
    os.environ["LONGTIENGVIET_APP"] = str(app)
    # Same early loader as the GUI and the VieNeu worker: the bundled Visual C++ runtime must be in
    # memory before pip's own native helpers or the probe import anything.
    sys.path.insert(0, str(app))
    from runtime import use_bundled_vc_runtime

    use_bundled_vc_runtime()
    base = Path(sys.executable)
    venv = data / "venv"
    python = venv / "Scripts" / "python.exe"
    wheels = app / "wheels"

    with (data / "setup-offline.log").open("a", encoding="utf-8") as log:
        def step(text):
            print(text, flush=True)
            log.write(f"\n[{datetime.now():%H:%M:%S}] {text}\n")
            log.flush()

        def run_python(executable, *arguments):
            command = [str(executable), "-X", "utf8", *(str(argument) for argument in arguments)]
            log.write("$ " + subprocess.list2cmdline(command) + "\n")
            log.flush()
            return subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                  creationflags=subprocess.CREATE_NO_WINDOW).returncode

        def fail(text):
            log.write(f"FAILED: {text}\n")
            print(text + f"\nXem nhật ký: {data / 'setup-offline.log'}", flush=True)
            return 1

        log.write(f"\n=== {datetime.now():%Y-%m-%d %H:%M:%S} setup_offline | app={app} | data={data} ===\n")
        if not wheels.is_dir() or not (app / "requirements-win-x64.txt").is_file():
            return fail("Thiếu thư mục wheels hoặc requirements-win-x64.txt trong thư mục ứng dụng.")
        if not python.is_file():
            step("Đang tạo môi trường Python ảo…")
            if run_python(base, "-I", "-m", "venv", venv):
                return fail("Không tạo được môi trường Python ảo. Hãy kiểm tra quyền ghi thư mục dữ liệu.")
        step("Đang cài thư viện Python từ gói đi kèm (không cần Internet)…")
        code = run_python(python, "-I", "-m", "pip", "--isolated", "install", "--disable-pip-version-check",
                          "--no-compile", "--only-binary=:all:", "--no-index", "--find-links", wheels,
                          "-r", app / "requirements-win-x64.txt")
        if code:
            return fail("Không cài được thư viện Python từ gói đi kèm. Có thể tệp cài bị hỏng; hãy tải lại bộ cài.")
        step("Đang kiểm tra xung đột phiên bản…")
        if run_python(python, "-I", "-m", "pip", "--isolated", "check"):
            return fail("pip check phát hiện xung đột giữa các thư viện.")
        step("Đang nạp thư viện gốc để kiểm tra (Tk, FFmpeg, ONNX, Whisper)…")
        if run_python(python, "-I", "-c", PROBE):
            return fail("Không nạp được thư viện gốc. Thử cài lại; nếu vẫn lỗi, gửi setup-offline.log cho người hỗ trợ.")
        location = app / ".data-folder"
        temporary = location.with_name(".data-folder.tmp")
        temporary.write_text(str(data), encoding="utf-8")
        temporary.replace(location)
        (venv / ".ready").touch()
        # Mo-Long-Tieng-Viet.cmd recognises this marker and reuses the environment instead of rebuilding it.
        (venv / ".longtiengviet-deps-v2").touch()
        step(f"Môi trường đã sẵn sàng: {python}")
        log.write("OK\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
