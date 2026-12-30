"""Async wrappers for spooled temp files and temp directory objects"""

import asyncio
from functools import partial

from ..base import AsyncBase
from ..threadpool.utils import (
    cond_delegate_to_executor,
    delegate_to_executor,
    proxy_property_directly,
)


@cond_delegate_to_executor(
    "close",
    "flush",
    "isatty",
    "read",
    "readline",
    "readlines",
    "seek",
    "tell",
    "truncate",
)
@proxy_property_directly("closed", "encoding", "mode", "name", "newlines")
class AsyncSpooledTemporaryFile(AsyncBase):
    """Async wrapper for SpooledTemporaryFile class"""

    def __init__(self, file, loop, executor):
        super().__init__(file, loop, executor)
        self._rollover = None

    async def _wait_for_rollover(self):
        """Let a rollover started by another task finish before using the file"""
        while self._rollover is not None and not self._rollover.done():
            await asyncio.wait([self._rollover])

    async def rollover(self):
        """Move the contents to disk, sharing a rollover already in progress"""
        if self._rollover is None or self._rollover.done():
            self._rollover = self._loop.run_in_executor(
                self._executor, self._file.rollover
            )
        await asyncio.shield(self._rollover)

    async def fileno(self):
        await self.rollover()
        return self._file.fileno()

    async def _check(self):
        if self._file._rolled:
            return
        max_size = self._file._max_size
        if max_size and self._file.tell() > max_size:
            await self.rollover()

    async def write(self, s):
        """Implementation to anticipate rollover"""
        await self._wait_for_rollover()
        if self._file._rolled:
            cb = partial(self._file.write, s)
            return await self._loop.run_in_executor(self._executor, cb)

        file = self._file._file  # reference underlying base IO object
        rv = file.write(s)
        await self._check()
        return rv

    async def writelines(self, iterable):
        """Implementation to anticipate rollover"""
        await self._wait_for_rollover()
        if self._file._rolled:
            cb = partial(self._file.writelines, iterable)
            return await self._loop.run_in_executor(self._executor, cb)

        file = self._file._file  # reference underlying base IO object
        rv = file.writelines(iterable)
        await self._check()
        return rv


@delegate_to_executor("cleanup")
@proxy_property_directly("name")
class AsyncTemporaryDirectory:
    """Async wrapper for TemporaryDirectory class"""

    def __init__(self, file, loop, executor):
        self._file = file
        self._loop = loop
        self._executor = executor

    async def close(self):
        await self.cleanup()
