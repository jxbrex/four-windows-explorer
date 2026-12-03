import ctypes
import struct
import tempfile
import threading
import unittest
from ctypes import wintypes
from pathlib import Path
from unittest.mock import patch

import main


DESCRIPTOR = 49300
CONTENTS = 49301
DV_E_TYMED = 0x80040069 - 0x100000000
E_FAIL = 0x80004005 - 0x100000000
READ = ctypes.WINFUNCTYPE(
    wintypes.LONG,
    ctypes.c_void_p,
    ctypes.c_void_p,
    wintypes.ULONG,
    ctypes.POINTER(wintypes.ULONG),
)
RELEASE = ctypes.WINFUNCTYPE(wintypes.ULONG, ctypes.c_void_p)
GETDATA = ctypes.WINFUNCTYPE(
    wintypes.LONG,
    ctypes.c_void_p,
    ctypes.POINTER(main._FORMATETC),
    ctypes.POINTER(main._STGMEDIUM),
)


class FakeStream:
    def __init__(self, data):
        self.data = data
        self.position = 0
        self.read_callback = READ(self.read)
        self.release_callback = RELEASE(lambda this: 0)
        self.vtable = (ctypes.c_void_p * 4)()
        self.vtable[2] = ctypes.cast(self.release_callback, ctypes.c_void_p).value
        self.vtable[3] = ctypes.cast(self.read_callback, ctypes.c_void_p).value
        self.interface = ctypes.c_void_p(ctypes.addressof(self.vtable))
        self.pointer = ctypes.c_void_p(ctypes.addressof(self.interface))

    def read(self, this, buffer, count, read_count):
        chunk = self.data[self.position : self.position + min(count, 7777)]
        if chunk:
            ctypes.memmove(buffer, chunk, len(chunk))
            self.position += len(chunk)
        if read_count:
            read_count.contents.value = len(chunk)
        return 0


class FakeDataObject:
    def __init__(
        self,
        descriptor,
        payloads,
        descriptor_medium,
        content_medium,
        fail_content_index=None,
    ):
        self.descriptor_medium = descriptor_medium
        self.content_medium = content_medium
        self.payloads = payloads
        self.fail_content_index = fail_content_index
        self.content_requests = []
        self.streams = []
        if descriptor_medium == main._TYMED_HGLOBAL:
            self.descriptor_handle = main._global_buffer(descriptor)
            self.descriptor_stream = None
        else:
            self.descriptor_stream = FakeStream(descriptor)
            self.streams.append(self.descriptor_stream)
            self.descriptor_handle = None
        self.get_data_callback = GETDATA(self.get_data)
        self.release_callback = RELEASE(lambda this: 0)
        self.vtable = (ctypes.c_void_p * 4)()
        self.vtable[2] = ctypes.cast(self.release_callback, ctypes.c_void_p).value
        self.vtable[3] = ctypes.cast(self.get_data_callback, ctypes.c_void_p).value
        self.interface = ctypes.c_void_p(ctypes.addressof(self.vtable))
        self.pointer = ctypes.c_void_p(ctypes.addressof(self.interface))

    def get_data(self, this, format_etc, medium):
        requested = format_etc.contents
        if (
            requested.cfFormat == DESCRIPTOR
            and requested.tymed == self.descriptor_medium
        ):
            medium.contents.tymed = self.descriptor_medium
            if self.descriptor_medium == main._TYMED_HGLOBAL:
                medium.contents.handle = self.descriptor_handle
            else:
                medium.contents.handle = self.descriptor_stream.pointer.value
            return 0
        if requested.cfFormat == CONTENTS and 0 <= requested.lindex < len(self.payloads):
            self.content_requests.append(requested.lindex)
            if requested.lindex == self.fail_content_index:
                return E_FAIL
            if requested.tymed == self.content_medium:
                payload = self.payloads[requested.lindex]
                medium.contents.tymed = self.content_medium
                if self.content_medium == main._TYMED_HGLOBAL:
                    medium.contents.handle = main._global_buffer(payload)
                else:
                    stream = FakeStream(payload)
                    self.streams.append(stream)
                    medium.contents.handle = stream.pointer.value
                return 0
        return DV_E_TYMED


class FakeOLE:
    def __init__(self, data_object):
        self.data_object = data_object

    def OleInitialize(self, value):
        return 0

    def OleGetClipboard(self, output):
        output._obj.value = self.data_object.pointer.value
        return 0

    def OleUninitialize(self):
        pass

    def ReleaseStgMedium(self, medium):
        item = ctypes.cast(medium, ctypes.POINTER(main._STGMEDIUM)).contents
        if item.tymed == main._TYMED_HGLOBAL:
            main._KERNEL32.GlobalFree(item.handle)
        elif item.tymed == main._TYMED_ISTREAM:
            main._com_release(item.handle)


def make_descriptor(names):
    data = bytearray(4 + len(names) * main._FILEDESCRIPTORW_SIZE)
    struct.pack_into("<I", data, 0, len(names))
    for index, name in enumerate(names):
        encoded = (name + "\0").encode("utf-16-le")
        offset = 4 + index * main._FILEDESCRIPTORW_SIZE + main._FILENAME_OFFSET
        data[offset : offset + len(encoded)] = encoded
    return bytes(data)


class VirtualFileTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.destination = Path(self.temporary.name)

    def tearDown(self):
        self.temporary.cleanup()

    def save(self, data_object, cancel_event=None):
        with patch.object(main, "_OLE32", FakeOLE(data_object)):
            with patch.object(
                main,
                "_virtual_clipboard_formats",
                return_value=(DESCRIPTOR, CONTENTS, True),
            ):
                return main.save_virtual_files(
                    self.destination, cancel_event=cancel_event
                )

    def test_global_descriptor_and_stream_content_save_outlook_attachment(self):
        payload = bytes(range(256)) * 1025 + b"end"
        data_object = FakeDataObject(
            make_descriptor(["报告.txt"]),
            [payload],
            main._TYMED_HGLOBAL,
            main._TYMED_ISTREAM,
        )

        saved = self.save(data_object)

        self.assertEqual(saved[0].name, "报告.txt")
        self.assertEqual(saved[0].read_bytes(), payload)

    def test_stream_descriptor_and_global_content_save_virtual_file(self):
        payload = b"sharepoint-content" * 1000
        data_object = FakeDataObject(
            make_descriptor(["sharepoint.bin"]),
            [payload],
            main._TYMED_ISTREAM,
            main._TYMED_HGLOBAL,
        )

        saved = self.save(data_object)

        self.assertEqual(saved[0].name, "sharepoint.bin")
        self.assertEqual(saved[0].read_bytes(), payload)

    def test_second_attachment_failure_reports_saved_first_attachment(self):
        data_object = FakeDataObject(
            make_descriptor(["one.txt", "two.txt"]),
            [b"one", b"two"],
            main._TYMED_HGLOBAL,
            main._TYMED_HGLOBAL,
            fail_content_index=1,
        )

        with self.assertRaises(main.PartialTransferError) as caught:
            self.save(data_object)

        self.assertEqual(caught.exception.completed, [self.destination / "one.txt"])
        self.assertEqual((self.destination / "one.txt").read_bytes(), b"one")
        self.assertFalse((self.destination / "two.txt").exists())

    def test_cancel_before_attachment_content_does_not_create_files(self):
        data_object = FakeDataObject(
            make_descriptor(["one.txt"]),
            [b"one"],
            main._TYMED_HGLOBAL,
            main._TYMED_HGLOBAL,
        )
        cancelled = threading.Event()
        cancelled.set()

        with self.assertRaises(main.OperationCancelled):
            self.save(data_object, cancel_event=cancelled)

        self.assertEqual(list(self.destination.iterdir()), [])
        self.assertEqual(data_object.content_requests, [])


if __name__ == "__main__":
    unittest.main()
