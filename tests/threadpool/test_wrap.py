from io import FileIO

import pytest

import aiofiles
from aiofiles.threadpool import wrap


@pytest.mark.parametrize("entity", [int, [1, 2, 3], lambda x: x**x, FileIO])
def test_threadpool_wrapper_negative(entity):
    """Raising TypeError when wrapping unsupported entities."""

    with pytest.raises(TypeError):
        wrap(entity)


async def test_wrap_public_api_preserves_open_file(tmp_path):
    path = tmp_path / "open.txt"
    path.write_text("first\nsecond\n", encoding="utf-8")

    with path.open(encoding="utf-8") as file:
        assert file.readline() == "first\n"
        wrapped = aiofiles.wrap(file)
        assert await wrapped.readline() == "second\n"
        await wrapped.close()
        assert file.closed
