"""Run with the build venv on the target OS. Only app code and web assets are bundled."""
import os
import shutil
from pathlib import Path
import subprocess
import sys

root = Path(__file__).resolve().parents[1]
os.chdir(root)
mac = sys.platform == "darwin"
if not mac and sys.platform != "win32":
    raise SystemExit("Build on macOS or Windows")
args = [sys.executable, "-m", "PyInstaller", "--clean", "--noconfirm", "--windowed",
        "--name", "OpenCompany", "--paths", ".", "--specpath", "build",
        "--icon", str(root / "desktop" / ("OpenCompany.icns" if mac else "OpenCompany.ico")),
        "--add-data", str(root / "opencompany" / "web") + ":opencompany/web"]
if mac:
    args += ["--osx-bundle-identifier", "org.opencompany.desktop"]
subprocess.run(args + ["desktop/launcher.py"], check=True)
binary = "dist/OpenCompany.app/Contents/MacOS/OpenCompany" if mac else "dist/OpenCompany/OpenCompany.exe"
subprocess.run([binary, "--smoke"], check=True, timeout=45)
if mac:
    subprocess.run(["codesign", "--verify", "--deep", "--strict", "dist/OpenCompany.app"], check=True)
    # ditto preserves the executable bit and framework links that Finder needs.
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["ditto", "dist/OpenCompany.app", str(Path(tmp) / "OpenCompany.app")], check=True)
        shutil.copy2("desktop/OpenCompany-browser.command", tmp)
        subprocess.run(["ditto", "-c", "-k", tmp, "dist/OpenCompany-macOS.zip"], check=True)
else:
    shutil.make_archive("dist/OpenCompany-Windows", "zip", "dist", "OpenCompany")
