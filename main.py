from __future__ import annotations

import ctypes
import errno
import io
import json
import os
import shutil
import struct
import threading
import time
import tkinter as tk
from ctypes import wintypes
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from tkinter import messagebox, simpledialog, ttk
from typing import Literal, Sequence


APP_VERSION = "0.9.0"

COLUMNS = {
    "kind": "类型",
    "size": "大小",
    "modified": "修改日期",
}
FOLDER_ICON_DATA = "iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAYAAAAf8/9hAAAB2klEQVR42o2Tz2qTQRTFf/fOly/pF5sgtnkEQRQpFBeujCAudN2+gOBOXyEUl4IPYjcuVMRV0SCCdFNEUBSsi9LEtqS0+dfMzHWRP7XUmh4YBi5zzzmcOxdGsOdLzgw1Q62GmtXUrKZMgUx7YDVOk1xFZJkAkBgIn5dy3a3NpwYLPsSBCBRmkhgiz+T2xzdTHey/XrxXmiu8Cu2IKpgZmjr29vqd5tbhB6eoAQYxTSSRyPvdQfZk8eG6TwD2W/0HpYxw0PZBBAdAW8CHLMsN7oyVDCBCcSapDmK7LsLbBCCfnykxf9kVLyhi5gBEIASz/FyMx92Gqgvid9y3Tz/LAAlAef5SoDBLLrqhxChbJ0g6djSBQk7dlQW9Bl9XRw5SobMNh/2pg4kW0XLGbCm9MXEQQsBpnmFU/ydQMJyjcxTf/UUQzWFgdp6fIQyCNRvdzREheO8Vs8h5IGoEL63tnXTiIC2kv8gS5dD3RypniRs5dUcHvd7Gj94XBJwZorvXG3Hgq+JCBYmKs9NHh7c5ke8NfXT3cf2lGYgZIoLZxv2LJGnVd70kZ6kXE+22YiO7+aJutZrKykocLcz0rTvBZcdRy4ni2i23BlT/1VWtGGtN4XfFZHk1jMt/ACiF1eOvfs4WAAAAAElFTkSuQmCC"
FILE_ICON_DATA = "iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAYAAAAf8/9hAAACHklEQVR42qWTvWtTURjGf+97z71JowmF2LSi9QN1UIR2KQUFUUT/g7o56uLgIoiK3lScxbUIrkIHXVx0cXUT52KVaLXVfig3TZr03vM6xGham8kHznTO8+N9npcDPboazxQYvlChOFGmeL5zmCgXJy6XAcxMwKTX4wDi+LWbnj6XVkq7r7189uhmINZKU+8AnBNfb7Z1aeXKjIjcm5qdDWanzIuI/QFwFpiGfBSVLp46UWabaotrvJ1bvvvuY+LGDhVvV+NYAQPQLS9F0nrbWytls970Vm9mlmbe1hsb/v38fFr78v3Wk+dvHlSrVTEz/QdgZhKoiggiKqKqknqRvZWynh4/GuwfFF+I/J0zl24cEBEfx7G67eMaEAUQBX+7yocRk2NHADRpbDTnap/zW0rsyntwCrVvCR8WVghd0AlqhveeyZMHydJMc6q2IwBAgMwbm6kHEcysG49Oti1b3AbQToScE4oDSuiUjt8wA/193x/QmZZcFDFY2kWg2lsw0i2pL8B7VCFZb/JpcZXIOQzw3uPNc3jfHkSAdt8ISpoZg8UCx0YraKCYGQO5CFVFMTJvEPUBiJkNOMka3mcrPxIJQ0eaZRwZHaFUCA2QMAyydru1MyDNfH5htRXgs2CkMkS38KTRZi3ZIB8FrP1sFIaHhvRrz9YwMxERu37/8fHN1MYbSSImvb9OcaqWei8uVFuq1V69ePpwuev/L/0CV0fsW5EFC3IAAAAASUVORK5CYII="
STATE_FILE = Path(
    os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))
) / "FourPaneExplorer" / "state.json"


@dataclass(frozen=True)
class Entry:
    path: Path
    name: str
    is_dir: bool
    size: int
    modified: float
    kind: str


def sort_entries(
    entries: list[Entry], sort: str, descending: bool
) -> list[Entry]:
    keys = {
        "name": lambda entry: entry.name.casefold(),
        "kind": lambda entry: (entry.kind.casefold(), entry.name.casefold()),
        "size": lambda entry: (entry.size, entry.name.casefold()),
        "modified": lambda entry: (entry.modified, entry.name.casefold()),
    }
    if sort not in keys:
        raise ValueError(f"不支持的排序字段：{sort}")
    entries.sort(key=keys[sort], reverse=descending)
    entries.sort(key=lambda entry: not entry.is_dir)
    return entries


def list_entries(
    directory: Path, sort: str = "modified", descending: bool = True
) -> tuple[list[Entry], int]:
    directory = Path(directory)
    if not directory.exists():
        raise FileNotFoundError(f"目录不存在：{directory}")
    if not directory.is_dir():
        raise NotADirectoryError(f"这不是文件夹：{directory}")

    entries = []
    skipped = 0
    with os.scandir(directory) as iterator:
        for item in iterator:
            try:
                is_dir = item.is_dir()
                stat = item.stat()
            except OSError:
                skipped += 1
                continue
            suffix = Path(item.name).suffix
            if is_dir:
                kind = "文件夹"
            elif suffix:
                kind = f"{suffix[1:].upper()} 文件"
            else:
                kind = "文件"
            entries.append(
                Entry(
                    path=Path(item.path),
                    name=item.name,
                    is_dir=is_dir,
                    size=0 if is_dir else stat.st_size,
                    modified=stat.st_mtime,
                    kind=kind,
                )
            )
    return sort_entries(entries, sort, descending), skipped


def list_drives(
    sort: str = "modified", descending: bool = True
) -> list[Entry]:
    if os.name != "nt":
        return []
    get_drives = ctypes.windll.kernel32.GetLogicalDrives
    get_drives.restype = wintypes.DWORD
    mask = get_drives()
    entries = []
    for index in range(26):
        letter = chr(ord("A") + index)
        if not mask & (1 << index):
            continue
        path = Path(f"{letter}:/")
        try:
            modified = path.stat().st_mtime
        except OSError:
            continue
        entries.append(
            Entry(
                path=path,
                name=f"磁盘 ({letter}:)",
                is_dir=True,
                size=0,
                modified=modified,
                kind="磁盘",
            )
        )
    return sort_entries(entries, sort, descending)


def unique_destination(target: Path, is_dir: bool) -> Path:
    target = Path(target)
    if not target.exists():
        return target

    stem = target.name if is_dir else target.stem
    suffix = "" if is_dir else target.suffix
    number = 1
    while True:
        candidate = target.with_name(f"{stem} ({number}){suffix}")
        if not candidate.exists():
            return candidate
        number += 1


def _validate_transfer(source: Path, destination_dir: Path) -> None:
    if not source.is_dir():
        return
    source_resolved = source.resolve()
    destination_resolved = destination_dir.resolve()
    if (
        destination_resolved == source_resolved
        or source_resolved in destination_resolved.parents
    ):
        raise ValueError(f"不能把“{source.name}”复制或移动到它自身或子文件夹中")


class OperationCancelled(Exception):
    def __init__(self, completed: Sequence[Path] = ()) -> None:
        self.completed = list(completed)
        super().__init__(f"操作已取消；此前已完成 {len(self.completed)} 项")


class PartialTransferError(OSError):
    def __init__(self, completed: Sequence[Path], cause: Exception) -> None:
        self.completed = list(completed)
        super().__init__(
            f"{cause}；失败前已完成 {len(self.completed)} 项："
            + "、".join(str(path) for path in self.completed)
        )


def _copy_file(
    source: Path,
    target: Path,
    cancel_event: threading.Event | None = None,
) -> None:
    source = Path(source)
    target = Path(target)
    created = False
    try:
        if cancel_event and cancel_event.is_set():
            raise OperationCancelled()
        with target.open("xb"):
            pass
        created = True
        shutil.copy2(source, target)
    except Exception:
        if created:
            try:
                target.unlink()
            except OSError:
                pass
        raise


def _copy_directory(
    source: Path,
    target: Path,
    cancel_event: threading.Event | None = None,
    symlinks: bool = False,
) -> None:
    created = False
    try:
        if cancel_event and cancel_event.is_set():
            raise OperationCancelled()
        target.mkdir()
        created = True
        shutil.copytree(
            source,
            target,
            copy_function=lambda src, dst: _copy_file(
                Path(src), Path(dst), cancel_event=cancel_event
            ),
            dirs_exist_ok=True,
            symlinks=symlinks,
        )
    except Exception:
        if created:
            try:
                shutil.rmtree(target)
            except OSError:
                pass
        raise


def _move_path(
    source: Path,
    target: Path,
    cancel_event: threading.Event | None = None,
) -> None:
    try:
        os.rename(source, target)
        return
    except OSError as error:
        if error.errno != errno.EXDEV:
            raise

    if source.is_dir() and not source.is_symlink():
        _copy_directory(
            source,
            target,
            cancel_event=cancel_event,
            symlinks=True,
        )
        if cancel_event and cancel_event.is_set():
            shutil.rmtree(target)
            raise OperationCancelled()
        shutil.rmtree(source)
    elif source.is_symlink():
        target.symlink_to(
            os.readlink(source), target_is_directory=source.is_dir()
        )
        source.unlink()
    else:
        _copy_file(source, target, cancel_event=cancel_event)
        if cancel_event and cancel_event.is_set():
            target.unlink()
            raise OperationCancelled()
        source.unlink()


def transfer(
    sources: Sequence[Path],
    destination_dir: Path,
    operation: Literal["copy", "cut"],
    cancel_event: threading.Event | None = None,
) -> list[Path]:
    if operation not in {"copy", "cut"}:
        raise ValueError("文件操作只能是复制或剪切")
    destination_dir = Path(destination_dir)
    if not destination_dir.is_dir():
        raise NotADirectoryError(f"目标文件夹不可用：{destination_dir}")

    transferred = []
    for item in sources:
        if cancel_event and cancel_event.is_set():
            raise OperationCancelled(transferred)
        try:
            source = Path(item)
            if not source.exists() and not source.is_symlink():
                raise FileNotFoundError(f"源文件不存在：{source}")
            if operation == "cut" and source.parent.resolve() == destination_dir.resolve():
                continue

            _validate_transfer(source, destination_dir)
            source_is_dir = source.is_dir()
            target = unique_destination(
                destination_dir / source.name, is_dir=source_is_dir
            )
            if operation == "copy":
                if source_is_dir:
                    _copy_directory(source, target, cancel_event=cancel_event)
                else:
                    _copy_file(source, target, cancel_event=cancel_event)
            else:
                _move_path(source, target, cancel_event=cancel_event)
            transferred.append(target)
        except OperationCancelled as error:
            raise OperationCancelled(transferred) from error
        except Exception as error:
            if transferred:
                raise PartialTransferError(transferred, error) from error
            raise
    return transferred


def _validate_name(name: str) -> None:
    if not name or name in {".", ".."}:
        raise ValueError("名称不能为空")
    if any(character in '\\/:*?"<>|' or ord(character) < 32 for character in name):
        raise ValueError('名称不能包含 \\ / : * ? " < > | 或控制字符')
    if name.endswith((" ", ".")):
        raise ValueError("名称不能以空格或句点结尾")
    reserved = {"CON", "PRN", "AUX", "NUL"}
    reserved.update(f"COM{number}" for number in range(1, 10))
    reserved.update(f"LPT{number}" for number in range(1, 10))
    if name.split(".")[0].upper() in reserved:
        raise ValueError("名称使用了 Windows 保留字")


def rename_path(source: Path, new_name: str) -> Path:
    source = Path(source)
    _validate_name(new_name)
    if new_name == source.name:
        return source

    target = source.with_name(new_name)
    same_path = os.path.normcase(str(source)) == os.path.normcase(str(target))
    if target.exists() and not same_path:
        raise FileExistsError(f"同名文件或文件夹已存在：{new_name}")
    source.rename(target)
    return target


def create_folder(directory: Path, name: str) -> Path:
    _validate_name(name)
    target = Path(directory) / name
    target.mkdir()
    return target


class _SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("wFunc", wintypes.UINT),
        ("pFrom", wintypes.LPCWSTR),
        ("pTo", wintypes.LPCWSTR),
        ("fFlags", wintypes.WORD),
        ("fAnyOperationsAborted", wintypes.BOOL),
        ("hNameMappings", ctypes.c_void_p),
        ("lpszProgressTitle", wintypes.LPCWSTR),
    ]


def recycle(paths: Sequence[Path], owner_hwnd: int = 0) -> None:
    if os.name != "nt":
        raise OSError("当前版本仅支持在 Windows 中移入回收站")

    absolute_paths = []
    for item in paths:
        path = Path(item)
        if not path.exists() and not path.is_symlink():
            raise FileNotFoundError(f"文件不存在：{path}")
        absolute_paths.append(str(path.absolute()))
    if not absolute_paths:
        return

    source_buffer = ctypes.create_unicode_buffer("\0".join(absolute_paths) + "\0\0")
    operation = _SHFILEOPSTRUCTW(
        hwnd=owner_hwnd,
        wFunc=3,
        pFrom=ctypes.cast(source_buffer, wintypes.LPCWSTR),
        pTo=None,
        fFlags=0x0004 | 0x0010 | 0x0040 | 0x0400 | 0x2000,
        fAnyOperationsAborted=False,
        hNameMappings=None,
        lpszProgressTitle=None,
    )
    shell32 = ctypes.windll.shell32
    shell32.SHFileOperationW.argtypes = [ctypes.POINTER(_SHFILEOPSTRUCTW)]
    shell32.SHFileOperationW.restype = ctypes.c_int
    result = shell32.SHFileOperationW(ctypes.byref(operation))
    if result != 0:
        raise OSError(f"无法移入回收站，Windows 错误代码：{result}")
    if operation.fAnyOperationsAborted:
        raise OSError("删除操作已取消")


_CF_HDROP = 15
_USER32 = ctypes.WinDLL("user32", use_last_error=True)
_KERNEL32 = ctypes.WinDLL("kernel32", use_last_error=True)
_SHELL32 = ctypes.WinDLL("shell32", use_last_error=True)
_USER32.OpenClipboard.argtypes = [wintypes.HWND]
_USER32.OpenClipboard.restype = wintypes.BOOL
_USER32.CloseClipboard.argtypes = []
_USER32.CloseClipboard.restype = wintypes.BOOL
_USER32.EmptyClipboard.argtypes = []
_USER32.EmptyClipboard.restype = wintypes.BOOL
_USER32.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
_USER32.RegisterClipboardFormatW.restype = wintypes.UINT
_USER32.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
_USER32.IsClipboardFormatAvailable.restype = wintypes.BOOL
_USER32.GetClipboardData.argtypes = [wintypes.UINT]
_USER32.GetClipboardData.restype = wintypes.HANDLE
_USER32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
_USER32.SetClipboardData.restype = wintypes.HANDLE
_USER32.GetClipboardSequenceNumber.argtypes = []
_USER32.GetClipboardSequenceNumber.restype = wintypes.DWORD
_KERNEL32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
_KERNEL32.GlobalAlloc.restype = wintypes.HANDLE
_KERNEL32.GlobalLock.argtypes = [wintypes.HANDLE]
_KERNEL32.GlobalLock.restype = ctypes.c_void_p
_KERNEL32.GlobalUnlock.argtypes = [wintypes.HANDLE]
_KERNEL32.GlobalUnlock.restype = wintypes.BOOL
_KERNEL32.GlobalFree.argtypes = [wintypes.HANDLE]
_KERNEL32.GlobalFree.restype = wintypes.HANDLE
_SHELL32.DragQueryFileW.argtypes = [
    wintypes.HANDLE,
    wintypes.UINT,
    wintypes.LPWSTR,
    wintypes.UINT,
]
_SHELL32.DragQueryFileW.restype = wintypes.UINT


def _open_clipboard() -> None:
    for _ in range(5):
        if _USER32.OpenClipboard(0):
            return
        time.sleep(0.05)
    raise OSError("剪贴板正被其他程序占用，请稍后重试")


def _global_buffer(data: bytes) -> int:
    handle = _KERNEL32.GlobalAlloc(0x0042, len(data))
    if not handle:
        raise MemoryError("无法分配剪贴板内存")
    pointer = _KERNEL32.GlobalLock(handle)
    if not pointer:
        _KERNEL32.GlobalFree(handle)
        raise MemoryError("无法锁定剪贴板内存")
    ctypes.memmove(pointer, data, len(data))
    _KERNEL32.GlobalUnlock(handle)
    return handle


def _set_clipboard_bytes(clipboard_format: int, data: bytes) -> None:
    handle = _global_buffer(data)
    if not _USER32.SetClipboardData(clipboard_format, handle):
        _KERNEL32.GlobalFree(handle)
        raise OSError("无法写入 Windows 文件剪贴板")


def write_file_clipboard(
    paths: Sequence[Path], operation: Literal["copy", "cut"]
) -> int:
    if operation not in {"copy", "cut"}:
        raise ValueError("剪贴板操作只能是复制或剪切")
    absolute_paths = []
    for item in paths:
        path = Path(item)
        if not path.exists() and not path.is_symlink():
            raise FileNotFoundError(f"文件不存在：{path}")
        absolute_paths.append(str(path.absolute()))
    if not absolute_paths:
        raise ValueError("没有可写入剪贴板的文件")

    header = struct.pack("<IiiII", 20, 0, 0, 0, 1)
    file_list = ("\0".join(absolute_paths) + "\0\0").encode("utf-16-le")
    effect_format = _USER32.RegisterClipboardFormatW("Preferred DropEffect")
    if not effect_format:
        raise OSError("无法注册复制或剪切格式")
    effect = 2 if operation == "cut" else 1
    _open_clipboard()
    try:
        if not _USER32.EmptyClipboard():
            raise OSError("无法清空 Windows 剪贴板")
        _set_clipboard_bytes(_CF_HDROP, header + file_list)
        _set_clipboard_bytes(effect_format, struct.pack("<I", effect))
        return _USER32.GetClipboardSequenceNumber()
    finally:
        _USER32.CloseClipboard()


def read_file_clipboard() -> tuple[
    list[Path], Literal["copy", "cut"], int
] | None:
    if not _USER32.IsClipboardFormatAvailable(_CF_HDROP):
        return None
    _open_clipboard()
    try:
        handle = _USER32.GetClipboardData(_CF_HDROP)
        if not handle:
            raise OSError("无法读取 Windows 文件剪贴板")
        count = _SHELL32.DragQueryFileW(handle, 0xFFFFFFFF, None, 0)
        if not count:
            return None
        paths = []
        for index in range(count):
            length = _SHELL32.DragQueryFileW(handle, index, None, 0)
            buffer = ctypes.create_unicode_buffer(length + 1)
            if not _SHELL32.DragQueryFileW(handle, index, buffer, length + 1):
                raise OSError("读取剪贴板中的文件路径失败")
            paths.append(Path(buffer.value))

        operation: Literal["copy", "cut"] = "copy"
        effect_format = _USER32.RegisterClipboardFormatW("Preferred DropEffect")
        if effect_format and _USER32.IsClipboardFormatAvailable(effect_format):
            effect_handle = _USER32.GetClipboardData(effect_format)
            if effect_handle:
                pointer = _KERNEL32.GlobalLock(effect_handle)
                if pointer:
                    effect = ctypes.c_uint32.from_address(pointer).value
                    _KERNEL32.GlobalUnlock(effect_handle)
                    if effect == 2:
                        operation = "cut"
        return paths, operation, _USER32.GetClipboardSequenceNumber()
    finally:
        _USER32.CloseClipboard()


def clear_file_clipboard(sequence: int) -> bool:
    if _USER32.GetClipboardSequenceNumber() != sequence:
        return False
    _open_clipboard()
    try:
        if _USER32.GetClipboardSequenceNumber() != sequence:
            return False
        if not _USER32.EmptyClipboard():
            raise OSError("无法清理已完成的剪切记录")
        return True
    finally:
        _USER32.CloseClipboard()


_OLE32 = ctypes.WinDLL("ole32", use_last_error=True)
_OLE32.OleInitialize.argtypes = [ctypes.c_void_p]
_OLE32.OleInitialize.restype = wintypes.LONG
_OLE32.OleUninitialize.argtypes = []
_OLE32.OleUninitialize.restype = None
_OLE32.OleGetClipboard.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
_OLE32.OleGetClipboard.restype = wintypes.LONG
_OLE32.ReleaseStgMedium.argtypes = [ctypes.c_void_p]
_OLE32.ReleaseStgMedium.restype = None
_KERNEL32.GlobalSize.argtypes = [wintypes.HANDLE]
_KERNEL32.GlobalSize.restype = ctypes.c_size_t

_TYMED_HGLOBAL = 1
_TYMED_ISTREAM = 4
_FILEDESCRIPTORA_SIZE = 332
_FILEDESCRIPTORW_SIZE = 592
_FILENAME_OFFSET = 72


class _FORMATETC(ctypes.Structure):
    _fields_ = [
        ("cfFormat", wintypes.WORD),
        ("ptd", ctypes.c_void_p),
        ("dwAspect", wintypes.DWORD),
        ("lindex", wintypes.LONG),
        ("tymed", wintypes.DWORD),
    ]


class _STGMEDIUM(ctypes.Structure):
    _fields_ = [
        ("tymed", wintypes.DWORD),
        ("handle", ctypes.c_void_p),
        ("pUnkForRelease", ctypes.c_void_p),
    ]


def _check_hresult(result: int, action: str) -> None:
    if result < 0:
        raise OSError(f"{action}失败，HRESULT：0x{result & 0xFFFFFFFF:08X}")


def _com_method(interface, index: int, restype, *argtypes):
    vtable_address = ctypes.cast(
        interface, ctypes.POINTER(ctypes.c_void_p)
    ).contents.value
    method_address = ctypes.cast(
        vtable_address, ctypes.POINTER(ctypes.c_void_p)
    )[index]
    prototype = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)
    return prototype(method_address)


def _com_release(interface) -> None:
    _com_method(interface, 2, wintypes.ULONG)(interface)


def _get_clipboard_medium(
    data_object, clipboard_format: int, index: int, storage_types: int
) -> _STGMEDIUM:
    get_data = _com_method(
        data_object,
        3,
        wintypes.LONG,
        ctypes.POINTER(_FORMATETC),
        ctypes.POINTER(_STGMEDIUM),
    )
    last_result = None
    for storage_type in (_TYMED_HGLOBAL, _TYMED_ISTREAM):
        if not storage_types & storage_type:
            continue
        format_etc = _FORMATETC(
            cfFormat=clipboard_format,
            ptd=None,
            dwAspect=1,
            lindex=index,
            tymed=storage_type,
        )
        medium = _STGMEDIUM()
        result = get_data(data_object, ctypes.byref(format_etc), ctypes.byref(medium))
        if result >= 0:
            return medium
        last_result = result
    if last_result is not None:
        _check_hresult(last_result, "读取虚拟文件数据")
    raise ValueError("未指定可读取的剪贴板存储类型")


def _read_global(handle: int) -> bytes:
    size = _KERNEL32.GlobalSize(handle)
    pointer = _KERNEL32.GlobalLock(handle)
    if not pointer:
        raise OSError("无法锁定虚拟文件描述信息")
    try:
        return ctypes.string_at(pointer, size)
    finally:
        _KERNEL32.GlobalUnlock(handle)


def _virtual_file_names(data: bytes, wide: bool) -> list[str]:
    if len(data) < 4:
        raise OSError("虚拟文件描述信息不完整")
    count = struct.unpack_from("<I", data)[0]
    descriptor_size = _FILEDESCRIPTORW_SIZE if wide else _FILEDESCRIPTORA_SIZE
    name_size = 520 if wide else 260
    encoding = "utf-16-le" if wide else "mbcs"
    expected_size = 4 + count * descriptor_size
    if len(data) < expected_size:
        raise OSError("虚拟文件描述信息长度不正确")

    names = []
    for index in range(count):
        offset = 4 + index * descriptor_size + _FILENAME_OFFSET
        raw_name = data[offset : offset + name_size]
        if wide:
            end = next(
                (
                    position
                    for position in range(0, name_size, 2)
                    if raw_name[position : position + 2] == b"\0\0"
                ),
                name_size,
            )
        else:
            end = raw_name.find(b"\0")
            if end < 0:
                end = name_size
        name = Path(raw_name[:end].decode(encoding)).name
        _validate_name(name)
        names.append(name)
    return names


def _write_stream(
    stream, output, cancel_event: threading.Event | None = None
) -> None:
    read = _com_method(
        stream,
        3,
        wintypes.LONG,
        ctypes.c_void_p,
        wintypes.ULONG,
        ctypes.POINTER(wintypes.ULONG),
    )
    buffer = ctypes.create_string_buffer(64 * 1024)
    while True:
        if cancel_event and cancel_event.is_set():
            raise OperationCancelled()
        count = wintypes.ULONG()
        _check_hresult(
            read(stream, buffer, len(buffer), ctypes.byref(count)),
            "读取虚拟文件内容",
        )
        if not count.value:
            return
        output.write(buffer.raw[: count.value])


def _write_global(
    handle: int, output, cancel_event: threading.Event | None = None
) -> None:
    size = _KERNEL32.GlobalSize(handle)
    pointer = _KERNEL32.GlobalLock(handle)
    if not pointer:
        raise OSError("无法锁定虚拟文件内容")
    try:
        for offset in range(0, size, 64 * 1024):
            if cancel_event and cancel_event.is_set():
                raise OperationCancelled()
            output.write(ctypes.string_at(pointer + offset, min(64 * 1024, size - offset)))
    finally:
        _KERNEL32.GlobalUnlock(handle)


def _write_virtual_file(
    data_object,
    clipboard_format: int,
    index: int,
    output,
    cancel_event: threading.Event | None = None,
) -> None:
    medium = _get_clipboard_medium(
        data_object, clipboard_format, index, _TYMED_HGLOBAL | _TYMED_ISTREAM
    )
    try:
        if medium.tymed == _TYMED_ISTREAM:
            _write_stream(medium.handle, output, cancel_event=cancel_event)
        elif medium.tymed == _TYMED_HGLOBAL:
            _write_global(medium.handle, output, cancel_event=cancel_event)
        else:
            raise OSError("剪贴板返回了不支持的虚拟文件存储格式")
    finally:
        _OLE32.ReleaseStgMedium(ctypes.byref(medium))


def _virtual_clipboard_formats() -> tuple[int, int, bool] | None:
    contents_format = _USER32.RegisterClipboardFormatW("FileContents")
    if not contents_format or not _USER32.IsClipboardFormatAvailable(contents_format):
        return None
    for name, wide in (("FileGroupDescriptorW", True), ("FileGroupDescriptor", False)):
        descriptor_format = _USER32.RegisterClipboardFormatW(name)
        if descriptor_format and _USER32.IsClipboardFormatAvailable(descriptor_format):
            return descriptor_format, contents_format, wide
    return None


def has_virtual_file_clipboard() -> bool:
    return _virtual_clipboard_formats() is not None


def save_virtual_files(
    destination_dir: Path, cancel_event: threading.Event | None = None
) -> list[Path]:
    destination_dir = Path(destination_dir)
    if not destination_dir.is_dir():
        raise NotADirectoryError(f"目标文件夹不可用：{destination_dir}")
    formats = _virtual_clipboard_formats()
    if formats is None:
        return []
    descriptor_format, contents_format, wide = formats

    _check_hresult(_OLE32.OleInitialize(None), "初始化 OLE 剪贴板")
    data_object = ctypes.c_void_p()
    try:
        _check_hresult(
            _OLE32.OleGetClipboard(ctypes.byref(data_object)),
            "获取 OLE 剪贴板",
        )
        medium = _get_clipboard_medium(
            data_object, descriptor_format, 0, _TYMED_HGLOBAL | _TYMED_ISTREAM
        )
        try:
            if medium.tymed == _TYMED_HGLOBAL:
                descriptor_data = _read_global(medium.handle)
            elif medium.tymed == _TYMED_ISTREAM:
                output = io.BytesIO()
                _write_stream(medium.handle, output, cancel_event=cancel_event)
                descriptor_data = output.getvalue()
            else:
                raise OSError("剪贴板返回了不支持的虚拟文件描述格式")
            names = _virtual_file_names(descriptor_data, wide)
        finally:
            _OLE32.ReleaseStgMedium(ctypes.byref(medium))

        saved = []
        for index, name in enumerate(names):
            if cancel_event and cancel_event.is_set():
                raise OperationCancelled(saved)
            target = unique_destination(destination_dir / name, is_dir=False)
            created = False
            try:
                with target.open("xb") as output:
                    created = True
                    _write_virtual_file(
                        data_object,
                        contents_format,
                        index,
                        output,
                        cancel_event=cancel_event,
                    )
            except Exception as error:
                if created:
                    try:
                        target.unlink()
                    except OSError:
                        pass
                if isinstance(error, OperationCancelled):
                    raise OperationCancelled(saved) from error
                if saved:
                    raise PartialTransferError(saved, error) from error
                raise
            saved.append(target)
        return saved
    finally:
        if data_object:
            _com_release(data_object)
        _OLE32.OleUninitialize()


def format_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value / 1024:.1f} TB"


def format_modified(timestamp: float) -> str:
    try:
        return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M:%S")
    except (OSError, OverflowError, ValueError):
        return ""


def load_state(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {}
    if not isinstance(data, dict):
        return {}
    directories = data.get("directories")
    if not isinstance(directories, list) or len(directories) != 4:
        return {}
    if any(value is not None and not isinstance(value, str) for value in directories):
        return {}
    active = data.get("active", 0)
    if isinstance(active, bool) or not isinstance(active, int) or not 0 <= active < 4:
        active = 0
    favorites = data.get("favorites", [])
    if not isinstance(favorites, list) or any(not isinstance(value, str) for value in favorites):
        favorites = []
    return {"directories": directories, "active": active, "favorites": favorites}


def save_state(
    path: Path,
    directories: list[str | None],
    active: int,
    favorites: Sequence[Path] = (),
) -> None:
    if len(directories) != 4:
        raise ValueError("必须保存四个窗格的目录")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    try:
        temporary.write_text(
            json.dumps(
                {
                    "directories": directories,
                    "active": active,
                    "favorites": [str(path) for path in favorites],
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        temporary.replace(path)
    finally:
        if temporary.exists():
            temporary.unlink()


class FilePane(tk.Frame):
    def __init__(
        self,
        master: tk.Misc,
        app: FourPaneExplorer,
        title: str,
        directory: Path | None,
    ) -> None:
        super().__init__(
            master,
            highlightthickness=2,
            highlightbackground="#C9C9C9",
            highlightcolor="#C9C9C9",
            background="white",
        )
        self.app = app
        self.current_dir = directory
        self.sort_column = "modified"
        self.descending = True
        self.history = [directory]
        self.history_index = 0
        self.entries: dict[str, Entry] = {}
        self.all_entries: list[Entry] = []
        self.skipped_entries = 0
        self.refresh_generation = 0
        self.refresh_pending = False
        self.refresh_queued = False
        self.filter_text = ""
        self.path_var = tk.StringVar(value=self.location_name())
        self.status_var = tk.StringVar()
        self.filter_var = tk.StringVar()

        toolbar = ttk.Frame(self, padding=4)
        toolbar.pack(fill=tk.X)
        ttk.Label(toolbar, text=title, width=5).pack(side=tk.LEFT)
        self.back_button = ttk.Button(toolbar, text="←", command=self.go_back, width=2)
        self.back_button.pack(side=tk.LEFT, padx=(0, 2))
        self.forward_button = ttk.Button(toolbar, text="→", command=self.go_forward, width=2)
        self.forward_button.pack(side=tk.LEFT, padx=(0, 2))
        self.up_button = ttk.Button(toolbar, text="↑", command=self.go_up, width=2)
        self.up_button.pack(side=tk.LEFT, padx=(0, 4))
        self.address = ttk.Entry(toolbar, textvariable=self.path_var)
        self.address.pack(side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Button(toolbar, text="转到", command=self.go_to_address, width=6).pack(
            side=tk.LEFT, padx=(4, 0)
        )

        self.filter_frame = ttk.Frame(self, padding=(4, 0, 4, 4))
        ttk.Label(self.filter_frame, text="筛选", width=5).pack(side=tk.LEFT)
        self.filter_entry = ttk.Entry(self.filter_frame, textvariable=self.filter_var)
        self.filter_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Button(self.filter_frame, text="清除", command=self.hide_filter, width=6).pack(
            side=tk.LEFT, padx=(4, 0)
        )
        self.filter_entry.bind("<KeyRelease>", self.on_filter_change)
        self.filter_entry.bind("<Escape>", lambda event: self.hide_filter())
        self.filter_entry.bind("<FocusIn>", lambda event: self.activate())

        self.list_frame = ttk.Frame(self)
        self.list_frame.pack(fill=tk.BOTH, expand=True)
        self.tree = ttk.Treeview(
            self.list_frame,
            columns=tuple(COLUMNS),
            show="tree headings",
            selectmode="extended",
        )
        vertical_scrollbar = ttk.Scrollbar(
            self.list_frame, orient=tk.VERTICAL, command=self.tree.yview
        )
        horizontal_scrollbar = ttk.Scrollbar(
            self.list_frame, orient=tk.HORIZONTAL, command=self.tree.xview
        )
        self.tree.configure(
            yscrollcommand=vertical_scrollbar.set,
            xscrollcommand=horizontal_scrollbar.set,
        )
        vertical_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        horizontal_scrollbar.pack(side=tk.BOTTOM, fill=tk.X)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.tree.heading("#0", text="名称", command=lambda: self.sort_by("name"))
        self.tree.column("#0", width=240, minwidth=100, anchor=tk.W, stretch=False)
        widths = {"kind": 100, "size": 90, "modified": 150}
        for column, label in COLUMNS.items():
            self.tree.heading(
                column, text=label, command=lambda name=column: self.sort_by(name)
            )
            self.tree.column(
                column,
                width=widths[column],
                minwidth=60,
                anchor=tk.W if column == "kind" else tk.E,
                stretch=False,
            )

        ttk.Label(self, textvariable=self.status_var, anchor=tk.W, padding=(5, 3)).pack(
            fill=tk.X
        )

        self.address.bind("<Return>", lambda event: self.go_to_address())
        self.tree.bind("<Double-1>", lambda event: self.open_selected())
        self.tree.bind("<Return>", lambda event: self.open_selected())
        self.tree.bind("<Button-3>", self.show_context_menu)
        self.tree.bind("<FocusIn>", lambda event: self.activate())
        self.address.bind("<FocusIn>", lambda event: self.activate())
        self._bind_activation(self)
        self.refresh()

    def _bind_activation(self, widget: tk.Misc) -> None:
        widget.bind("<Button-1>", lambda event: self.activate(), add=True)
        for child in widget.winfo_children():
            self._bind_activation(child)

    def location_name(self) -> str:
        return "此电脑" if self.current_dir is None else str(self.current_dir)

    def activate(self) -> None:
        self.app.set_active(self)

    def go_to_address(self) -> str:
        text = self.path_var.get().strip()
        if len(text) >= 2 and text[0] == text[-1] == '"':
            text = text[1:-1]
        if not text:
            self.path_var.set(self.location_name())
            return "break"
        if text in {"此电脑", "计算机"}:
            self.show_this_pc()
        else:
            self.navigate(Path(os.path.expanduser(text)))
        return "break"

    def show_filter(self) -> None:
        self.activate()
        self.filter_frame.pack(fill=tk.X, before=self.list_frame)
        self.filter_entry.focus_set()
        self.filter_entry.select_range(0, tk.END)

    def hide_filter(self) -> None:
        self.filter_frame.pack_forget()
        self.filter_text = ""
        self.filter_var.set("")
        self._apply_filter()
        self.tree.focus_set()

    def on_filter_change(self, event: tk.Event | None = None) -> None:
        self.filter_text = self.filter_var.get()
        self._apply_filter()

    def _apply_filter(self) -> None:
        keywords = self.filter_text.casefold().split()
        entries = [
            entry
            for entry in self.all_entries
            if all(keyword in entry.name.casefold() for keyword in keywords)
        ]
        self._show_entries(entries, preserve=True)
        if keywords:
            warning = f"；{self.skipped_entries} 项无法读取" if self.skipped_entries else ""
            self.status_var.set(f"{len(entries)} / {len(self.all_entries)} 项{warning}")

    def navigate(self, path: Path) -> bool:
        return self._navigate_to(path)

    def show_this_pc(self) -> bool:
        return self._navigate_to(None)

    def _navigate_to(self, location: Path | None, record: bool = True) -> bool:
        try:
            if location is None:
                entries = list_drives(self.sort_column, self.descending)
                skipped = 0
                location_name = "此电脑"
            else:
                location = Path(os.path.abspath(location))
                entries, skipped = list_entries(
                    location, self.sort_column, self.descending
                )
                location_name = str(location)
        except OSError as error:
            self.path_var.set(self.location_name())
            messagebox.showerror("无法打开文件夹", str(error), parent=self)
            return False

        self.refresh_generation += 1
        self.skipped_entries = skipped
        self._show_entries(entries)
        self.all_entries = entries
        self.filter_text = ""
        self.filter_var.set("")
        self.filter_frame.pack_forget()
        self.current_dir = location
        self.path_var.set(location_name)
        if record:
            self.history = self.history[: self.history_index + 1]
            if self.history[-1] != location:
                self.history.append(location)
            self.history_index = len(self.history) - 1
        return True

    def go_back(self) -> None:
        self.activate()
        if self.history_index > 0:
            target = self.history[self.history_index - 1]
            if self._navigate_to(target, record=False):
                self.history_index -= 1

    def go_forward(self) -> None:
        self.activate()
        if self.history_index + 1 < len(self.history):
            target = self.history[self.history_index + 1]
            if self._navigate_to(target, record=False):
                self.history_index += 1

    def go_up(self) -> None:
        self.activate()
        if self.current_dir is None:
            return
        parent = self.current_dir.parent
        if parent == self.current_dir:
            self.show_this_pc()
        else:
            self.navigate(parent)

    def refresh(self) -> None:
        self.refresh_generation += 1
        if self.refresh_pending:
            self.refresh_queued = True
            return
        self.refresh_pending = True
        generation = self.refresh_generation
        location = self.current_dir
        sort = self.sort_column
        descending = self.descending

        def post(callback, *args) -> None:
            try:
                self.app.after(0, callback, *args)
            except (RuntimeError, tk.TclError):
                pass

        def work() -> None:
            try:
                if location is None:
                    entries = list_drives(sort, descending)
                    skipped = 0
                else:
                    entries, skipped = list_entries(location, sort, descending)
            except Exception as error:
                post(
                    self._refresh_failed,
                    generation,
                    location,
                    sort,
                    descending,
                    str(error),
                )
            else:
                post(
                    self._refresh_succeeded,
                    generation,
                    location,
                    sort,
                    descending,
                    entries,
                    skipped,
                )

        threading.Thread(target=work, name="目录刷新", daemon=True).start()

    def _refresh_succeeded(
        self, generation, location, sort, descending, entries, skipped
    ) -> None:
        if (
            generation == self.refresh_generation
            and location == self.current_dir
            and sort == self.sort_column
            and descending == self.descending
        ):
            self.skipped_entries = skipped
            self.all_entries = entries
            self._apply_filter()
        self._finish_refresh()

    def _refresh_failed(
        self, generation, location, sort, descending, error: str
    ) -> None:
        if (
            generation == self.refresh_generation
            and location == self.current_dir
            and sort == self.sort_column
            and descending == self.descending
        ):
            self.status_var.set(f"刷新失败：{error}")
        self._finish_refresh()

    def _finish_refresh(self) -> None:
        self.refresh_pending = False
        if self.refresh_queued:
            self.refresh_queued = False
            self.refresh()

    def _show_entries(self, entries: list[Entry], preserve: bool = False) -> None:
        selected_paths = set(self.selected_paths()) if preserve else set()
        top = self.tree.yview()[0] if preserve else 0.0
        self.tree.delete(*self.tree.get_children())
        self.entries.clear()
        for index, entry in enumerate(entries):
            item_id = str(index)
            self.entries[item_id] = entry
            modified = format_modified(entry.modified)
            size = "" if entry.is_dir else format_size(entry.size)
            self.tree.insert(
                "",
                tk.END,
                iid=item_id,
                text=entry.name,
                image=self.app.folder_icon if entry.is_dir else self.app.file_icon,
                values=(entry.kind, size, modified),
            )
        if preserve:
            selection = [
                item_id
                for item_id, entry in self.entries.items()
                if entry.path in selected_paths
            ]
            self.tree.selection_set(selection)
            self.tree.yview_moveto(top)
        warning = f"；{self.skipped_entries} 项无法读取" if self.skipped_entries else ""
        self.status_var.set(f"{len(entries)} 项{warning}")

    def selected_paths(self) -> list[Path]:
        return [self.entries[item_id].path for item_id in self.tree.selection()]

    def sort_by(self, column: str) -> None:
        self.activate()
        if self.sort_column == column:
            self.descending = not self.descending
        else:
            self.sort_column = column
            self.descending = column == "modified"
        self.refresh()

    def open_selected(self) -> None:
        self.activate()
        paths = self.selected_paths()
        if len(paths) != 1:
            return
        path = paths[0]
        if path.is_dir():
            self.navigate(path)
            return
        try:
            os.startfile(path)
        except OSError as error:
            messagebox.showerror("无法打开文件", str(error), parent=self)

    def select_all(self) -> None:
        self.tree.selection_set(self.tree.get_children())
        self.tree.focus_set()

    def show_context_menu(self, event: tk.Event) -> str:
        self.activate()
        self.tree.focus_set()
        item_id = self.tree.identify_row(event.y)
        if item_id and item_id not in self.tree.selection():
            self.tree.selection_set(item_id)
        self.app.show_context_menu(self, event.x_root, event.y_root)
        return "break"


class FourPaneExplorer(tk.Tk):
    def __init__(self, state_file: Path = STATE_FILE) -> None:
        super().__init__()
        self.title(f"四窗格文件管理器 {APP_VERSION}")
        self.geometry("1400x900")
        self.minsize(1000, 650)
        self.status_var = tk.StringVar(value="就绪")
        self.state_file = state_file
        self.operation_running = False
        self.focus_refresh_pending = False
        self.cancel_requested = threading.Event()
        self.folder_icon = tk.PhotoImage(data=FOLDER_ICON_DATA)
        self.file_icon = tk.PhotoImage(data=FILE_ICON_DATA)

        self.rowconfigure(0, weight=1, uniform="panes")
        self.rowconfigure(1, weight=1, uniform="panes")
        self.columnconfigure(0, minsize=170)
        self.columnconfigure(1, weight=1, uniform="panes")
        self.columnconfigure(2, weight=1, uniform="panes")

        home = Path.home()
        state = load_state(state_file)
        self.favorites = [Path(value) for value in state.get("favorites", []) if value]
        sidebar = ttk.Frame(self, width=170, padding=4)
        sidebar.grid(row=0, column=0, rowspan=2, sticky="ns", padx=2, pady=2)
        sidebar.grid_propagate(False)
        ttk.Label(sidebar, text="常用文件夹").pack(anchor=tk.W, pady=(0, 4))
        self.favorite_tree = ttk.Treeview(
            sidebar, show="tree", selectmode="browse"
        )
        self.favorite_tree.pack(fill=tk.BOTH, expand=True)
        self.favorite_tree.bind("<ButtonRelease-1>", self.open_favorite)
        self.favorite_tree.bind("<Button-3>", self.show_favorite_menu)
        self.refresh_favorites()

        saved_directories = state.get("directories", [str(home)] * 4)
        directories = []
        for value in saved_directories:
            if value is None:
                directories.append(None)
            elif value:
                path = Path(value)
                directories.append(path if path.is_dir() else home)
            else:
                directories.append(home)

        self.panes = []
        for index in range(4):
            pane = FilePane(self, self, f"窗格 {index + 1}", directories[index])
            pane.grid(
                row=index // 2,
                column=index % 2 + 1,
                sticky="nsew",
                padx=2,
                pady=2,
            )
            self.panes.append(pane)
        self.active_pane = self.panes[state.get("active", 0)]
        self.set_active(self.active_pane)

        status_bar = ttk.Frame(self)
        status_bar.grid(row=2, column=0, columnspan=3, sticky="ew")
        ttk.Label(status_bar, textvariable=self.status_var, anchor=tk.W, padding=(6, 3)).pack(
            side=tk.LEFT, fill=tk.X, expand=True
        )
        self.cancel_button = ttk.Button(
            status_bar,
            text="取消操作",
            command=self.cancel_operation,
            state=tk.DISABLED,
        )
        self.cancel_button.pack(side=tk.RIGHT, padx=4)
        self.bind_all("<F5>", lambda event: self.active_pane.refresh())
        self.bind_all("<Alt-Up>", lambda event: self.active_pane.go_up())
        self.bind_all("<Alt-Left>", lambda event: self.active_pane.go_back())
        self.bind_all("<Alt-Right>", lambda event: self.active_pane.go_forward())
        self.bind_all("<Button-4>", lambda event: self.active_pane.go_back())
        self.bind_all("<Button-5>", lambda event: self.active_pane.go_forward())
        self.bind_all("<Control-l>", self.focus_address)
        self.bind_all("<Control-f>", lambda event: self.active_pane.show_filter())
        self.bind_all("<Control-a>", self.select_all)
        self.bind_all("<Control-c>", self.copy_selected)
        self.bind_all("<Control-x>", self.cut_selected)
        self.bind_all("<Control-v>", self.paste_files)
        self.bind_all("<F2>", self.rename_selected)
        self.bind_all("<Control-Shift-N>", self.new_folder)
        self.bind_all("<Delete>", self.delete_selected)
        self.bind("<FocusIn>", self.on_window_focus)
        self.protocol("WM_DELETE_WINDOW", self.close)

    def on_window_focus(self, event: tk.Event) -> None:
        if event.widget is not self or self.operation_running or self.focus_refresh_pending:
            return
        self.focus_refresh_pending = True
        self.after(250, self.refresh_after_focus)

    def refresh_after_focus(self) -> None:
        self.focus_refresh_pending = False
        if not self.operation_running:
            self.refresh_all()

    def set_active(self, pane: FilePane) -> None:
        self.active_pane = pane
        for item in self.panes:
            color = "#2563EB" if item is pane else "#C9C9C9"
            item.configure(highlightbackground=color, highlightcolor=color)

    def set_status(self, text: str) -> None:
        self.status_var.set(text)

    def cancel_operation(self) -> None:
        if self.operation_running:
            self.cancel_requested.set()
            self.cancel_button.configure(state=tk.DISABLED)
            self.set_status("正在取消文件操作……")

    def refresh_favorites(self) -> None:
        self.favorite_tree.delete(*self.favorite_tree.get_children())
        for index, path in enumerate(self.favorites):
            self.favorite_tree.insert(
                "",
                tk.END,
                iid=str(index),
                text=path.name or str(path),
                image=self.folder_icon,
            )

    def save_current_state(self) -> None:
        save_state(
            self.state_file,
            [None if pane.current_dir is None else str(pane.current_dir) for pane in self.panes],
            self.panes.index(self.active_pane),
            self.favorites,
        )

    def pin_active_folder(self) -> None:
        paths = self.active_pane.selected_paths()
        if len(paths) != 1 or not paths[0].is_dir():
            self.set_status("请只选择一个要固定的文件夹")
            return
        path = Path(os.path.abspath(paths[0]))
        if path in self.favorites:
            self.set_status("该文件夹已在常用列表中")
            return
        self.favorites.append(path)
        self.refresh_favorites()
        try:
            self.save_current_state()
        except OSError as error:
            self.show_error("常用文件夹保存失败", error)
        else:
            self.set_status(f"已固定：{path}")

    def open_favorite(self, event: tk.Event) -> None:
        item_id = self.favorite_tree.identify_row(event.y)
        if not item_id:
            return
        index = int(item_id)
        if index >= len(self.favorites):
            return
        path = self.favorites[index]
        if self.active_pane.navigate(path):
            self.set_status(f"已打开常用文件夹：{path}")

    def show_favorite_menu(self, event: tk.Event) -> str:
        item_id = self.favorite_tree.identify_row(event.y)
        if not item_id:
            return "break"
        self.favorite_tree.selection_set(item_id)
        menu = tk.Menu(self, tearoff=False)
        menu.add_command(label="取消固定", command=self.remove_favorite)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()
        return "break"

    def remove_favorite(self) -> None:
        selection = self.favorite_tree.selection()
        if not selection:
            return
        index = int(selection[0])
        if index < len(self.favorites):
            path = self.favorites.pop(index)
            self.refresh_favorites()
            try:
                self.save_current_state()
            except OSError as error:
                self.show_error("常用文件夹保存失败", error)
            else:
                self.set_status(f"已取消固定：{path}；磁盘文件夹未删除")

    def focus_address(self, event: tk.Event | None = None) -> str:
        self.active_pane.address.focus_set()
        self.active_pane.address.select_range(0, tk.END)
        return "break"

    def is_text_input(self) -> bool:
        return isinstance(self.focus_get(), (tk.Entry, ttk.Entry, tk.Text))

    def has_real_directory(self) -> bool:
        if self.active_pane.current_dir is None:
            self.set_status("“此电脑”页面只支持打开磁盘，请先进入文件夹")
            return False
        return True

    def select_all(self, event: tk.Event | None = None) -> str | None:
        if self.is_text_input():
            return None
        self.active_pane.select_all()
        return "break"

    def set_clipboard(self, operation: Literal["copy", "cut"]) -> str | None:
        if self.is_text_input():
            return None
        if not self.has_real_directory():
            return "break"
        if self.operation_running:
            self.set_status("请等待当前文件操作完成")
            return "break"
        paths = self.active_pane.selected_paths()
        if not paths:
            self.set_status("请先选择文件或文件夹")
            return "break"
        try:
            write_file_clipboard(paths, operation)
        except OSError as error:
            self.show_error("无法写入剪贴板", error)
        else:
            action = "复制" if operation == "copy" else "剪切"
            self.set_status(f"已{action} {len(paths)} 项，可粘贴到其他窗格或资源管理器")
        return "break"

    def copy_selected(self, event: tk.Event | None = None) -> str | None:
        return self.set_clipboard("copy")

    def cut_selected(self, event: tk.Event | None = None) -> str | None:
        return self.set_clipboard("cut")

    def paste_files(self, event: tk.Event | None = None) -> str | None:
        if self.is_text_input():
            return None
        if not self.has_real_directory():
            return "break"
        if self.operation_running:
            self.set_status("请等待当前文件操作完成")
            return "break"
        try:
            content = read_file_clipboard()
        except OSError as error:
            self.show_error("无法读取剪贴板", error)
            return "break"
        has_missing_sources = content is not None and any(
            not path.exists() and not path.is_symlink() for path in content[0]
        )
        virtual_available = has_virtual_file_clipboard()
        if content is None or (virtual_available and has_missing_sources):
            if not virtual_available:
                self.set_status("剪贴板中没有文件")
                return "break"
            destination = self.active_pane.current_dir
            self.set_status("正在粘贴虚拟文件……")
            self.run_background(
                lambda: save_virtual_files(
                    destination, cancel_event=self.cancel_requested
                ),
                self.finish_virtual_file_paste,
            )
            return "break"

        sources, operation, sequence = content
        destination = self.active_pane.current_dir
        action = "复制" if operation == "copy" else "移动"
        self.set_status(f"正在{action} {len(sources)} 项……")
        self.run_background(
            lambda: transfer(
                sources,
                destination,
                operation,
                cancel_event=self.cancel_requested,
            ),
            lambda result: self.finish_paste(operation, sequence, result),
        )
        return "break"

    def finish_virtual_file_paste(self, saved: list[Path]) -> None:
        self.refresh_all()
        if saved:
            self.set_status(f"已粘贴 {len(saved)} 个虚拟文件")
        else:
            self.set_status("虚拟文件剪贴板中没有可保存的文件")

    def finish_paste(
        self,
        operation: Literal["copy", "cut"],
        sequence: int,
        transferred: list[Path],
    ) -> None:
        self.refresh_all()
        if transferred:
            if operation == "cut":
                try:
                    clear_file_clipboard(sequence)
                except OSError:
                    self.set_status(f"已移动 {len(transferred)} 项，但剪贴板清理失败")
                    return
            action = "复制" if operation == "copy" else "移动"
            self.set_status(f"已{action} {len(transferred)} 项")
        else:
            self.set_status("源文件已在当前文件夹，无需移动")

    def run_background(self, work, on_success) -> None:
        if self.operation_running:
            return
        self.operation_running = True
        self.cancel_requested.clear()
        self.cancel_button.configure(state=tk.NORMAL)

        def runner() -> None:
            try:
                result = work()
            except Exception as error:
                self.after(0, self.background_failed, error)
            else:
                self.after(0, self.background_succeeded, result, on_success)

        threading.Thread(target=runner, name="文件操作", daemon=False).start()

    def background_succeeded(self, result, on_success) -> None:
        self.operation_running = False
        self.cancel_button.configure(state=tk.DISABLED)
        try:
            on_success(result)
        except Exception as error:
            self.show_error("操作完成，但界面更新失败", error)

    def background_failed(self, error: Exception) -> None:
        self.operation_running = False
        self.cancel_button.configure(state=tk.DISABLED)
        self.refresh_all()
        if isinstance(error, OperationCancelled):
            self.set_status(str(error))
            return
        self.set_status("文件操作失败")
        self.show_error("文件操作失败", error)

    def rename_selected(self, event: tk.Event | None = None) -> str | None:
        if self.is_text_input():
            return None
        if not self.has_real_directory():
            return "break"
        if self.operation_running:
            self.set_status("请等待当前文件操作完成")
            return "break"
        paths = self.active_pane.selected_paths()
        if len(paths) != 1:
            self.set_status("重命名前请只选择一项")
            return "break"
        source = paths[0]
        new_name = simpledialog.askstring(
            "重命名", "输入新名称：", initialvalue=source.name, parent=self
        )
        if new_name is None or new_name == source.name:
            return "break"
        try:
            rename_path(source, new_name)
        except (OSError, ValueError) as error:
            self.show_error("重命名失败", error)
        else:
            self.refresh_all()
            self.set_status(f"已重命名为：{new_name}")
        return "break"

    def new_folder(self, event: tk.Event | None = None) -> str | None:
        if self.is_text_input():
            return None
        if not self.has_real_directory():
            return "break"
        if self.operation_running:
            self.set_status("请等待当前文件操作完成")
            return "break"
        name = simpledialog.askstring(
            "新建文件夹", "输入文件夹名称：", initialvalue="新建文件夹", parent=self
        )
        if name is None:
            return "break"
        try:
            target = create_folder(self.active_pane.current_dir, name)
        except (OSError, ValueError) as error:
            self.show_error("新建文件夹失败", error)
        else:
            self.refresh_all()
            self.set_status(f"已创建：{target.name}")
        return "break"

    def delete_selected(self, event: tk.Event | None = None) -> str | None:
        if self.is_text_input():
            return None
        if not self.has_real_directory():
            return "break"
        if self.operation_running:
            self.set_status("请等待当前文件操作完成")
            return "break"
        paths = self.active_pane.selected_paths()
        if not paths:
            self.set_status("请先选择要删除的文件或文件夹")
            return "break"
        confirmed = messagebox.askyesno(
            "删除确认",
            f"确定将选中的 {len(paths)} 项移到 Windows 回收站吗？",
            icon="warning",
            parent=self,
        )
        if not confirmed:
            self.set_status("已取消删除")
            return "break"
        try:
            recycle(paths, self.winfo_id())
        except OSError as error:
            self.refresh_all()
            self.show_error("删除失败", error)
        else:
            self.refresh_all()
            self.set_status(f"已将 {len(paths)} 项移到回收站")
        return "break"

    def refresh_all(self) -> None:
        for pane in self.panes:
            pane.refresh()

    def show_context_menu(self, pane: FilePane, x: int, y: int) -> None:
        paths = pane.selected_paths()
        has_selection = bool(paths)
        can_pin = len(paths) == 1 and paths[0].is_dir()
        menu = tk.Menu(self, tearoff=False)
        menu.add_command(
            label="打开",
            command=pane.open_selected,
            state=tk.NORMAL if has_selection else tk.DISABLED,
        )
        menu.add_command(
            label="固定为常用文件夹",
            command=self.pin_active_folder,
            state=tk.NORMAL if can_pin else tk.DISABLED,
        )
        menu.add_separator()
        menu.add_command(
            label="复制",
            accelerator="Ctrl+C",
            command=self.copy_selected,
            state=tk.NORMAL if has_selection else tk.DISABLED,
        )
        menu.add_command(
            label="剪切",
            accelerator="Ctrl+X",
            command=self.cut_selected,
            state=tk.NORMAL if has_selection else tk.DISABLED,
        )
        menu.add_command(
            label="粘贴",
            accelerator="Ctrl+V",
            command=self.paste_files,
            state=(
                tk.NORMAL
                if _USER32.IsClipboardFormatAvailable(_CF_HDROP)
                or has_virtual_file_clipboard()
                else tk.DISABLED
            ),
        )
        menu.add_separator()
        menu.add_command(
            label="重命名",
            accelerator="F2",
            command=self.rename_selected,
            state=(
                tk.NORMAL if has_selection and not self.operation_running else tk.DISABLED
            ),
        )
        menu.add_command(
            label="新建文件夹",
            accelerator="Ctrl+Shift+N",
            command=self.new_folder,
            state=tk.DISABLED if self.operation_running else tk.NORMAL,
        )
        menu.add_command(
            label="删除到回收站",
            accelerator="Delete",
            command=self.delete_selected,
            state=(
                tk.NORMAL if has_selection and not self.operation_running else tk.DISABLED
            ),
        )
        menu.add_separator()
        menu.add_command(label="刷新", accelerator="F5", command=pane.refresh)
        try:
            menu.tk_popup(x, y)
        finally:
            menu.grab_release()

    def show_error(self, title: str, error: Exception) -> None:
        messagebox.showerror(title, str(error), parent=self)

    def close(self) -> None:
        if self.operation_running:
            messagebox.showinfo("文件操作进行中", "请等待当前操作完成后再关闭。", parent=self)
            return
        try:
            self.save_current_state()
        except OSError as error:
            messagebox.showwarning("状态保存失败", str(error), parent=self)
            return
        self.destroy()


if __name__ == "__main__":
    FourPaneExplorer().mainloop()
