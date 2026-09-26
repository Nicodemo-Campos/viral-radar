from __future__ import annotations

import asyncio
import logging
import traceback
from typing import Callable

from PySide6.QtCore import (
    QObject,
    Signal,
    Slot,
)


logger = logging.getLogger(__name__)


class AsyncWorker(QObject):
    finished = Signal(object)
    failed = Signal(str)
    done = Signal()

    def __init__(
        self,
        fn: Callable,
        *args,
        **kwargs,
    ):
        super().__init__()
        self.fn = fn
        self.args = args
        self.kwargs = kwargs

    @Slot()
    def run(self) -> None:
        try:
            result = self.fn(
                *self.args,
                **self.kwargs,
            )

            if asyncio.iscoroutine(
                result
            ):
                result = asyncio.run(
                    result
                )

            self.finished.emit(
                result
            )

        except Exception:
            logger.exception(
                "Background job failed fn=%r",
                self.fn,
            )

            self.failed.emit(
                traceback.format_exc()
            )

        finally:
            self.done.emit()
