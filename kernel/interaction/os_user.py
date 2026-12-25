"""
MODULE: kernel.interaction.os_user
GOAL: Ask the operating system, not the environment, who the current user is: their home folder,
    whether a handle is a real console, and owner-only access to a file.
BUSINESS CONTEXT: DK-900f-1 / ADR-085 section 3.3. The answer key lies in the user's own config
    folder. A folder taken from HOME or APPDATA could be chosen by the caller, who could then
    sign with a key of its own.
ARCHITECTURE: One implementation per platform. Windows uses the process token (profile folder,
    user SID, a protected DACL) and GetConsoleMode, because the null device claims to be a
    terminal there; POSIX uses the password database and file modes. No Leafcutter imports.
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

logger = logging.getLogger(__name__)

if sys.platform == "win32":
    import ctypes
    import msvcrt
    from ctypes import wintypes

    _TOKEN_QUERY = 0x0008
    _TOKEN_USER = 1
    _DACL_ONLY_PROTECTED = 0x00000004 | 0x80000000
    _FULL_PATH_CHARS = 32768

    def _library(name: str) -> ctypes.WinDLL:
        """Load a system library that reports the last error."""
        return ctypes.WinDLL(name, use_last_error=True)

    def _require(succeeded: int) -> None:
        """Raise the last Windows error if a call reports failure."""
        if not succeeded:
            raise ctypes.WinError(ctypes.get_last_error())

    def _token() -> wintypes.HANDLE:
        """Open the token of this process for reading."""
        kernel32, advapi32 = _library("kernel32"), _library("advapi32")
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        advapi32.OpenProcessToken.argtypes = [
            wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
        token = wintypes.HANDLE()
        _require(advapi32.OpenProcessToken(
            kernel32.GetCurrentProcess(), _TOKEN_QUERY, ctypes.byref(token)))
        return token

    def _close(handle: wintypes.HANDLE) -> None:
        """Close a system handle."""
        kernel32 = _library("kernel32")
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle(handle)

    def user_home() -> Path:
        """Return the profile folder of the user running this process."""
        userenv = _library("userenv")
        userenv.GetUserProfileDirectoryW.argtypes = [
            wintypes.HANDLE, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
        token = _token()
        try:
            size = wintypes.DWORD(_FULL_PATH_CHARS)
            buffer = ctypes.create_unicode_buffer(_FULL_PATH_CHARS)
            _require(userenv.GetUserProfileDirectoryW(token, buffer, ctypes.byref(size)))
            return Path(buffer.value)
        finally:
            _close(token)

    def user_config_root() -> Path:
        """Return the folder under which programs keep this user's settings."""
        return user_home() / "AppData" / "Roaming"

    def _user_sid() -> str:
        """Return the security identifier of the user running this process."""
        advapi32, kernel32 = _library("advapi32"), _library("kernel32")
        advapi32.GetTokenInformation.argtypes = [
            wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD)]
        advapi32.ConvertSidToStringSidW.argtypes = [
            ctypes.c_void_p, ctypes.POINTER(wintypes.LPWSTR)]
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        token = _token()
        try:
            buffer = ctypes.create_string_buffer(1024)
            used = wintypes.DWORD()
            _require(advapi32.GetTokenInformation(
                token, _TOKEN_USER, buffer, len(buffer), ctypes.byref(used)))
            sid = ctypes.c_void_p.from_buffer(buffer)
            text = wintypes.LPWSTR()
            _require(advapi32.ConvertSidToStringSidW(sid, ctypes.byref(text)))
            try:
                return str(text.value)
            finally:
                kernel32.LocalFree(text)
        finally:
            _close(token)

    def restrict_to_owner(path: Path) -> None:
        """Give the current user alone access to a file and stop it inheriting any."""
        advapi32, kernel32 = _library("advapi32"), _library("kernel32")
        advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [
            wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p]
        advapi32.SetFileSecurityW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_void_p]
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        descriptor = ctypes.c_void_p()
        _require(advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW(
            f"D:P(A;;FA;;;{_user_sid()})", 1, ctypes.byref(descriptor), None))
        try:
            _require(advapi32.SetFileSecurityW(str(path), _DACL_ONLY_PROTECTED, descriptor))
        finally:
            kernel32.LocalFree(descriptor)

    def is_console(fileno: int) -> bool:
        """Return True only for a handle of a real console (never the null device or a pipe)."""
        kernel32 = _library("kernel32")
        kernel32.GetConsoleMode.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        try:
            handle = msvcrt.get_osfhandle(fileno)
        except OSError as exc:
            logger.warning("cannot look at file descriptor %s: %s", fileno, exc)
            return False
        return bool(kernel32.GetConsoleMode(handle, ctypes.byref(wintypes.DWORD())))

else:
    import pwd

    def user_home() -> Path:
        """Return the home folder the password database records for this user."""
        return Path(pwd.getpwuid(os.getuid()).pw_dir)

    def user_config_root() -> Path:
        """Return the folder under which programs keep this user's settings."""
        if sys.platform == "darwin":
            return user_home() / "Library" / "Application Support"
        return user_home() / ".config"

    def restrict_to_owner(path: Path) -> None:
        """Give the owner alone access to a file."""
        try:
            os.chmod(path, 0o600)
        except OSError as exc:
            logger.warning("cannot restrict %s: %s", path, exc)
            raise

    def is_console(fileno: int) -> bool:
        """Return True if the descriptor is a terminal."""
        return os.isatty(fileno)


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [python-coder]: The user's folder comes from the system, never from a variable the
#   caller sets. (#DK-900f-1)
# ====================================================================
