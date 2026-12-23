"""Read-only play/pause state that players publish to Windows, with bounded waits.

    https://learn.microsoft.com/uwp/api/windows.media.control
No player is controlled. Titles stay in memory, only to tell which player it is.
"""

from __future__ import annotations

import ctypes
import os
from contextlib import ExitStack
from time import monotonic, sleep

from meocosub2.media_observation import MediaSession, WindowIdentity
from meocosub2.windows_audio import _call, _guid, _output, _query

MANAGER_CLASS = "Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager"
MANAGER_STATICS = "2050c4ee-11a0-57de-aed7-c97c70338245"
ASYNC_INFO = "00000036-0000-0000-c000-000000000046"
MAX_SESSIONS = 32
READ_DEADLINE_S = 0.2
PROPERTY_STORE = "886d8eeb-8cf2-4446-8d02-cdba1dbdcf99"
APP_USER_MODEL = "9f4c2855-9f79-4b39-a8d0-e1d42de1d5f3"
APP_USER_MODEL_ID = 5
VT_LPWSTR = 31
ASYNC_STARTED, ASYNC_COMPLETED = 0, 1


class _PropertyKey(ctypes.Structure):
    _fields_ = [("format", ctypes.c_ubyte * 16), ("id", ctypes.c_uint32)]


class _PropertyValue(ctypes.Structure):
    _fields_ = [
        ("kind", ctypes.c_uint16),
        ("reserved", ctypes.c_uint16 * 3),
        ("text", ctypes.c_void_p),
        ("padding", ctypes.c_void_p),
    ]


def _value(pointer, index: int, kind):
    value = kind()
    if _call(pointer, index, (ctypes.c_void_p,), ctypes.byref(value)) < 0:
        raise OSError("Media session query failed")
    return value.value


def _text(runtime, pointer, index: int) -> str:
    handle = ctypes.c_void_p()
    if _call(pointer, index, (ctypes.c_void_p,), ctypes.byref(handle)) < 0:
        raise OSError("Media session query failed")
    try:
        length = ctypes.c_uint32()
        buffer = runtime.WindowsGetStringRawBuffer(handle, ctypes.byref(length))
        return ctypes.wstring_at(buffer, length.value) if length.value else ""
    finally:
        runtime.WindowsDeleteString(handle)


def _await(stack: ExitStack, operation, deadline: float):
    """Poll one WinRT operation; an unfinished one is cancelled, not abandoned."""
    info = _query(stack, operation, ASYNC_INFO)
    while (status := _value(info, 7, ctypes.c_int)) == ASYNC_STARTED:
        if monotonic() >= deadline:
            _call(info, 9, ())
            raise OSError("Media session query timed out")
        sleep(0.002)
    if status != ASYNC_COMPLETED:
        raise OSError("Media session query failed")
    return _output(stack, operation, 8)


def _playback_rate(stack: ExitStack, playback) -> float | None:
    try:
        return _value(_output(stack, playback, 10), 6, ctypes.c_double)
    except OSError:
        return None  # Publishing a rate is optional.


def _read_session(runtime, session, deadline: float) -> MediaSession:
    with ExitStack() as stack:
        playback = _output(stack, session, 9)
        properties = _await(stack, _output(stack, session, 7), deadline)
        return MediaSession(
            app_id=_text(runtime, session, 6),
            title=_text(runtime, properties, 6),
            status=_value(playback, 7, ctypes.c_int),
            rate=_playback_rate(stack, playback),
        )


def _runtime():
    runtime = ctypes.WinDLL("combase")
    runtime.RoInitialize.argtypes, runtime.RoInitialize.restype = [ctypes.c_int], ctypes.c_int32
    runtime.WindowsCreateString.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_void_p]
    runtime.WindowsCreateString.restype = ctypes.c_int32
    runtime.WindowsDeleteString.argtypes = [ctypes.c_void_p]
    runtime.WindowsGetStringRawBuffer.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    runtime.WindowsGetStringRawBuffer.restype = ctypes.c_void_p
    runtime.RoGetActivationFactory.argtypes = [ctypes.c_void_p] * 3
    runtime.RoGetActivationFactory.restype = ctypes.c_int32
    return runtime


def _manager_statics(stack: ExitStack, runtime):
    name, factory = ctypes.c_void_p(), ctypes.c_void_p()
    if runtime.WindowsCreateString(MANAGER_CLASS, len(MANAGER_CLASS), ctypes.byref(name)) < 0:
        raise OSError("Media sessions unavailable")
    try:
        result = runtime.RoGetActivationFactory(
            name, ctypes.byref(_guid(MANAGER_STATICS)), ctypes.byref(factory)
        )
    finally:
        runtime.WindowsDeleteString(name)
    if result < 0:
        raise OSError("Media sessions unavailable")
    stack.callback(_call, factory, 2, ())
    return factory


def _window_app_id(window: int) -> str:
    shell, ole = ctypes.WinDLL("shell32"), ctypes.WinDLL("ole32")
    shell.SHGetPropertyStoreForWindow.argtypes = [ctypes.c_void_p] * 3
    shell.SHGetPropertyStoreForWindow.restype = ctypes.c_int32
    ole.PropVariantClear.argtypes = [ctypes.c_void_p]
    store, value = ctypes.c_void_p(), _PropertyValue()
    key = _PropertyKey(_guid(APP_USER_MODEL), APP_USER_MODEL_ID)
    result = shell.SHGetPropertyStoreForWindow(
        window, ctypes.byref(_guid(PROPERTY_STORE)), ctypes.byref(store)
    )
    if result < 0:
        return ""
    with ExitStack() as stack:
        stack.callback(_call, store, 2, ())
        stack.callback(ole.PropVariantClear, ctypes.byref(value))
        types = (ctypes.c_void_p, ctypes.c_void_p)
        if _call(store, 5, types, ctypes.byref(key), ctypes.byref(value)) < 0:
            return ""
        return ctypes.wstring_at(value.text) if value.kind == VT_LPWSTR and value.text else ""


def _identify(window: int) -> WindowIdentity:
    user = ctypes.WinDLL("user32")
    user.GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
    caption = ctypes.create_unicode_buffer(1024)
    user.GetWindowTextW(window, caption, len(caption))
    return WindowIdentity(_window_app_id(window), caption.value)


def _read_sessions(runtime) -> list[MediaSession]:
    deadline = monotonic() + READ_DEADLINE_S
    with ExitStack() as stack:
        statics = _manager_statics(stack, runtime)
        manager = _await(stack, _output(stack, statics, 6), deadline)
        view = _output(stack, manager, 7)
        sessions = []
        for index in range(min(_value(view, 7, ctypes.c_uint32), MAX_SESSIONS)):
            with ExitStack() as session_stack:
                session = _output(session_stack, view, 6, (ctypes.c_uint32,), index)
                sessions.append(_read_session(runtime, session, deadline))
        return sessions


def read_media(window: int) -> tuple[WindowIdentity, list[MediaSession]] | None:
    """None means Windows gave no answer, which is never evidence of a pause."""
    if os.name != "nt" or not window:
        return None
    runtime = _runtime()
    if runtime.RoInitialize(1) < 0:
        return None
    try:
        return _identify(window), _read_sessions(runtime)
    except (OSError, ValueError):
        return None
    finally:
        runtime.RoUninitialize()
