"""Storage keys are opaque, server-generated paths: nothing in a key may leave the storage root."""

import pytest


@pytest.mark.parametrize("key", ["", "/etc/passwd", "../x", "a/../../x", "a\\..\\..\\x", "C:/Windows/x",
                                 "originals/ab/c:stream", "\\\\server\\share\\x"])
def test_keys_cannot_escape_the_storage_root(tmp_path, key):
    from ag_core.storage import LocalFileStorage

    with pytest.raises(ValueError):
        LocalFileStorage(str(tmp_path)).local_path(key)


def test_stored_originals_round_trip_and_delete(tmp_path):
    from ag_core.storage import LocalFileStorage

    storage = LocalFileStorage(str(tmp_path))
    with storage.stage_stream(iter(["Ελληνικό κείμενο".encode()]), 1024) as staged:
        key = storage.put_file(staged)
    with storage.open(key) as fh:
        assert fh.read().decode() == "Ελληνικό κείμενο"
    assert storage.delete(key) and not storage.exists(key)  # a read-only original can still be deleted
    assert storage.delete(key) is False
