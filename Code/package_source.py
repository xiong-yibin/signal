"""在项目根目录生成独立源码快照，包括重建发送文件和报告所需的脚本。"""
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZipFile, ZIP_DEFLATED
import os

ROOT = Path(__file__).resolve().parents[1]


def main():
    files = [ROOT / name for name in ("main.py", "README.md", "requirements.txt", "pytest.ini")]
    for folder in ("src", "tests", "Code", "Demo"):
        files.extend((ROOT / folder).glob("*.py"))
    with NamedTemporaryFile(dir=ROOT / "Code", delete=False) as f:
        temp = Path(f.name)
    try:
        with ZipFile(temp, "w", ZIP_DEFLATED) as z:
            for path in sorted(files):
                z.write(path, path.relative_to(ROOT).as_posix())
        os.replace(temp, ROOT / "Code" / "source.zip")
    finally:
        temp.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
