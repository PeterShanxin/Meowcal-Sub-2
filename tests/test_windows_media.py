import ctypes
import os
from contextlib import ExitStack
from time import monotonic, sleep

import pytest

import meocosub2.windows_media as media
from meocosub2.media_observation import WindowIdentity
from tests.test_windows_audio import Interface, output

pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows Runtime ABI")


class Operation:
    """One asynchronous Windows Runtime call that reports the given states in turn."""

    def __init__(self, *states):
        self.operation, self.info, self.result = Interface(), Interface(), Interface()
        self.states, self.cancelled = list(states), 0

        def query(_guid, result):
            output(result, self.info.pointer)
            return 0

        def status(result):
            state = self.states.pop(0) if len(self.states) > 1 else self.states[0]
            ctypes.cast(result, ctypes.POINTER(ctypes.c_int))[0] = state
            return 0

        def cancel():
            self.cancelled += 1
            return 0

        self.operation.method(0, (ctypes.c_void_p, ctypes.c_void_p), query)
        self.info.method(7, (ctypes.c_void_p,), status)
        self.info.method(9, (), cancel)
        self.operation.returns(8, (), self.result)


def test_a_finished_operation_yields_its_result_and_releases_it():
    call = Operation(0, 0, 1)
    with ExitStack() as stack:
        result = media._await(stack, call.operation.pointer, monotonic() + 5)
        assert result.value == call.result.pointer.value
    assert call.info.releases == call.result.releases == 1
    assert call.cancelled == 0


def test_an_operation_past_its_deadline_is_cancelled():
    call = Operation(0)
    with ExitStack() as stack, pytest.raises(OSError):
        media._await(stack, call.operation.pointer, monotonic())
    assert call.cancelled == call.info.releases == 1


@pytest.mark.parametrize("failure", [2, 3])
def test_a_cancelled_or_failed_operation_gives_no_result(failure):
    call = Operation(failure)
    with ExitStack() as stack, pytest.raises(OSError):
        media._await(stack, call.operation.pointer, monotonic() + 5)
    assert call.result.releases == 0


def test_this_windows_answers_for_a_window_with_no_player(monkeypatch):
    # The first query on a machine also starts the service that answers it.
    monkeypatch.setattr(media, "READ_DEADLINE_S", 10.0)
    desktop = ctypes.windll.user32.GetShellWindow() or ctypes.windll.user32.GetDesktopWindow()
    # The app gives a read 0.2 seconds, which a busy machine can exceed. Then
    # there is no answer, and the app asks again later.
    deadline = monotonic() + 10
    while (answer := media.read_media(desktop)) is None and monotonic() < deadline:
        sleep(0.1)
    assert answer is not None, "Windows gave no answer in 10 seconds"
    window, sessions = answer
    assert isinstance(window, WindowIdentity)
    assert isinstance(sessions, list)


def test_no_window_gives_no_answer():
    assert media.read_media(0) is None
