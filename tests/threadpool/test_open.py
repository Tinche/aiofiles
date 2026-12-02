import asyncio
from concurrent.futures import ThreadPoolExecutor
from io import BufferedWriter, FileIO
from pathlib import Path
from threading import Event

import pytest

from aiofiles.threadpool import open as aioopen

RESOURCES_DIR = Path(__file__).parent.parent / "resources"
TEST_FILE = RESOURCES_DIR / "test_file1.txt"
TEST_FILE_CONTENTS = "0123456789"


@pytest.mark.parametrize("mode", ["r", "rb"])
async def test_file_not_found(mode):
    filename = "non_existent"

    try:
        open(filename, mode=mode)
    except Exception as e:
        expected = e

    assert expected

    try:
        await aioopen(filename, mode=mode)
    except Exception as e:
        actual = e

    assert actual

    assert actual.errno == expected.errno
    assert str(actual) == str(expected)


async def test_file_async_context_aexit():
    async with aioopen(TEST_FILE) as fp:
        pass

    with pytest.raises(ValueError):
        line = await fp.read()

    async with aioopen(TEST_FILE) as fp:
        line = await fp.read()
        assert line == TEST_FILE_CONTENTS


async def test_file_async_context_aexit_uses_configured_executor():
    await asyncio.get_running_loop().shutdown_default_executor()

    with ThreadPoolExecutor() as executor:
        async with aioopen(TEST_FILE, executor=executor) as file:
            pass

    assert file.closed


@pytest.mark.parametrize("fail_close", [False, True])
async def test_file_async_context_aexit_survives_cancellation(
    tmp_path, monkeypatch, fail_close
):
    path = tmp_path / "buffered.bin"
    data = b"buffered write"
    loop = asyncio.get_running_loop()
    worker_busy = asyncio.Event()
    leaving_context = asyncio.Event()
    release_worker = Event()
    file = None
    errors = []
    close_error = OSError("failed to close buffered file")

    if fail_close:

        class FailingExit(BufferedWriter):
            def __exit__(self, *exc_details):
                super().__exit__(*exc_details)
                raise close_error

        def open_with_failing_exit(path, *_args, **_kwargs):
            return FailingExit(FileIO(path, "w"))

        monkeypatch.setattr("aiofiles.threadpool.sync_open", open_with_failing_exit)
    loop.set_exception_handler(
        lambda _loop, context: errors.append(context["exception"])
    )

    def occupy_executor():
        loop.call_soon_threadsafe(worker_busy.set)
        release_worker.wait()

    async def write_file(executor):
        nonlocal file
        async with aioopen(path, "wb", executor=executor) as file:
            await file.write(data)
            loop.run_in_executor(executor, occupy_executor)
            await worker_busy.wait()
            # The exit submits the close before the waiting test runs again.
            leaving_context.set()

    with ThreadPoolExecutor(max_workers=1) as executor:
        task = asyncio.create_task(write_file(executor))
        try:
            await asyncio.wait_for(leaving_context.wait(), timeout=5)
            assert not file.closed
            assert path.read_bytes() == b""
            task.cancel()
            with pytest.raises(asyncio.CancelledError) as cancelled:
                await asyncio.wait_for(task, timeout=5)
        finally:
            release_worker.set()

        await loop.run_in_executor(executor, lambda: None)
        assert file.closed
        assert path.read_bytes() == data
        assert cancelled.value.__traceback__ is not None
        assert errors == ([close_error] if fail_close else [])


async def test_filetask_async_context_aexit():
    async def _process_test_file(file_ctx, sleep_time: float = 1.0):
        nonlocal file_ref
        async with file_ctx as fp:
            file_ref = file_ctx._obj
            await asyncio.sleep(sleep_time)
            await fp.read()

    cancel_time, sleep_time = 0.1, 10
    assert cancel_time <= (sleep_time / 10)

    file_ref = None
    file_ctx = aioopen(TEST_FILE)

    task = asyncio.create_task(
        _process_test_file(file_ctx=file_ctx, sleep_time=sleep_time)
    )
    try:
        await asyncio.wait_for(task, timeout=cancel_time)
    except asyncio.TimeoutError:
        assert task.cancelled

    assert file_ref.closed
