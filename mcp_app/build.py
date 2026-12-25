"""Builds the folder that is uploaded to AppSail. Works on macOS, Windows and Linux.

The CLI zips the folder as it is and does not run pip, so the packages have to
be inside. The platform options fetch Linux files: some packages have compiled
code, and a macOS or Windows copy of that does not load on AppSail.
"""
import pathlib
import shutil
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
BUILD = HERE / "build"
SOURCES = ["main.py", "app.py", "tools.py", "store.py"]  # add your own files and folders here

if BUILD.exists():
    shutil.rmtree(BUILD)
BUILD.mkdir()
subprocess.run(
    [
        sys.executable, "-m", "pip", "install",
        "--disable-pip-version-check", "--quiet", "--no-deps", "--no-compile",
        "--platform", "manylinux2014_x86_64", "--implementation", "cp",
        "--python-version", "3.13", "--only-binary=:all:",
        "--requirement", str(HERE / "requirements.txt"), "--target", str(BUILD),
    ],
    check=True,
)
for name in SOURCES:
    if (HERE / name).is_dir():
        shutil.copytree(HERE / name, BUILD / name)
    else:
        shutil.copy2(HERE / name, BUILD / name)
print(f"Built {BUILD}")
