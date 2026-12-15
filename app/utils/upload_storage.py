"""File storage shared by document and world guideline uploads."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import mkdtemp

from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

UPLOAD_FOLDER = Path(__file__).resolve().parents[1] / "uploads"


@contextmanager
def save_upload(file: FileStorage, root: str | Path) -> Iterator[Path]:
    """Keep the file when its database record commits inside the context."""
    root = Path(root)
    root.mkdir(exist_ok=True, parents=True)
    original = file.filename or ""
    name = secure_filename(original)
    if "." not in name:
        name = "upload." + secure_filename(original.rsplit(".", 1)[-1]).lower()
    directory = Path(mkdtemp(prefix="upload-", dir=root))
    path = directory / name
    try:
        file.save(path)
        yield path
    except BaseException:
        path.unlink(missing_ok=True)
        directory.rmdir()
        raise


def remove_upload(path: Path, root: Path) -> None:
    """Remove one managed file or a legacy flat file from the upload folder."""
    parent = path.parent.resolve()
    root = root.resolve()
    managed = parent.parent == root and parent.name.startswith("upload-")
    if parent == root or managed:
        path.unlink(missing_ok=True)
        if managed and parent.exists():
            parent.rmdir()
