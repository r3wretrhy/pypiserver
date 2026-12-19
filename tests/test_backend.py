from pathlib import Path

import pytest

from pypiserver.backend import listdir


def create_path(root: Path, path: Path):
    if path.is_absolute():
        raise ValueError(
            "Only test using relative paths"
            " to prevent leaking outside test environment"
        )
    fullpath = root / path
    if not fullpath.parent.exists():
        fullpath.parent.mkdir(parents=True)
    fullpath.touch()


valid_paths = ["direct-in-root.zip", "some/nested/pkg.zip"]


@pytest.mark.parametrize("path_name", valid_paths)
def test_listdir_generates_pkgfile_for_valid_package(tmp_path, path_name):
    path = Path(path_name)
    create_path(tmp_path, path)
    assert len(list(listdir(tmp_path))) == 1


invalid_paths = [
    ".hidden-pkg.zip",
    ".hidden/dir/pkg.zip",
    "in/between/.hidden/pkg.zip",
    "invalid-wheel.whl",
]


@pytest.mark.parametrize("path_name", invalid_paths)
def test_listdir_doesnt_generate_pkgfile_for_invalid_file(tmp_path, path_name):
    path = Path(path_name)
    create_path(tmp_path, path)
    assert not list(listdir(tmp_path))


def _make_simple_backend(tmp_path, hash_algo="sha256"):
    from types import SimpleNamespace
    from pypiserver.backend import SimpleFileBackend

    cfg = SimpleNamespace(roots=[str(tmp_path)], hash_algo=hash_algo)
    return SimpleFileBackend(cfg)


def test_simple_backend_caches_digests_for_unchanged_files(tmp_path, monkeypatch):
    import pypiserver.backend as backend_mod

    pkg_path = tmp_path / "demo-1.0.0.tar.gz"
    pkg_path.write_bytes(b"package payload v1")

    backend = _make_simple_backend(tmp_path)
    pkgs = list(backend.get_all_packages())
    assert len(pkgs) == 1
    pkg = pkgs[0]

    calls = 0
    real_digest = backend_mod.digest_file

    def counting_digest(file_path, hash_algo):
        nonlocal calls
        calls += 1
        return real_digest(file_path, hash_algo)

    monkeypatch.setattr(backend_mod, "digest_file", counting_digest)

    first = backend.digest(pkg)
    second = backend.digest(pkg)
    assert first is not None
    assert first == second
    assert calls == 1


def test_simple_backend_recomputes_digest_when_file_changes(tmp_path):
    pkg_path = tmp_path / "demo-1.0.0.tar.gz"
    pkg_path.write_bytes(b"short")

    backend = _make_simple_backend(tmp_path)
    pkg = list(backend.get_all_packages())[0]
    first = backend.digest(pkg)

    pkg_path.write_bytes(b"longer updated payload")
    second = backend.digest(pkg)
    assert first != second


def test_simple_backend_invalidates_digest_on_remove_and_add(tmp_path):
    import io

    backend = _make_simple_backend(tmp_path)
    backend.add_package("demo-1.0.0.tar.gz", io.BytesIO(b"aaaa"))
    pkg = list(backend.get_all_packages())[0]
    first = backend.digest(pkg)

    backend.remove_package(pkg)
    backend.add_package("demo-1.0.0.tar.gz", io.BytesIO(b"bbbb"))
    pkg2 = list(backend.get_all_packages())[0]
    second = backend.digest(pkg2)
    assert first != second


def test_simple_backend_digest_cache_is_bounded(tmp_path):
    for i in range(4):
        (tmp_path / f"pkg{i}-1.0.0.tar.gz").write_bytes(f"data-{i}".encode())

    backend = _make_simple_backend(tmp_path)
    backend._digest_cache_maxsize = 2
    for pkg in backend.get_all_packages():
        assert backend.digest(pkg) is not None
    assert len(backend._digest_cache) == 2


def test_simple_backend_digest_none_when_disabled(tmp_path):
    (tmp_path / "demo-1.0.0.tar.gz").write_bytes(b"payload")
    backend = _make_simple_backend(tmp_path, hash_algo=None)
    pkg = list(backend.get_all_packages())[0]
    assert backend.digest(pkg) is None
