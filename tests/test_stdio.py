import io
import sys
from threading import get_ident

import pytest

from aiofiles import stderr, stderr_bytes, stdin, stdin_bytes, stdout, stdout_bytes


async def test_stdio(capsys):
    await stdout.write("hello")
    await stderr.write("world")
    out, err = capsys.readouterr()
    assert out == "hello"
    assert err == "world"
    with pytest.raises(OSError):
        await stdin.read()


async def test_stdio_bytes(capsysbinary):
    await stdout_bytes.write(b"hello")
    await stderr_bytes.write(b"world")
    out, err = capsysbinary.readouterr()
    assert out == b"hello"
    assert err == b"world"
    with pytest.raises(OSError):
        await stdin_bytes.read()


async def test_stdio_reconfigure_uses_executor(monkeypatch):
    loop_thread = get_ident()
    with io.TextIOWrapper(io.BytesIO(), encoding="utf-8") as stream:
        reconfigure = stream.reconfigure

        def worker_reconfigure(**kwargs):
            assert get_ident() != loop_thread
            return reconfigure(**kwargs)

        with monkeypatch.context() as patches:
            patches.setattr(sys, "stdout", stream)
            patches.setattr(stream, "reconfigure", worker_reconfigure)
            await stdout.reconfigure(encoding="latin-1", write_through=True)
            await stdout.write("café")
            assert stream.buffer.getvalue() == "café".encode("latin-1")
