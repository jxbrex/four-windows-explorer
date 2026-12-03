import errno
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import main


class TransferTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.sources = self.root / "sources"
        self.sources.mkdir()
        self.destination = self.root / "destination"
        self.destination.mkdir()

    def tearDown(self):
        self.temporary.cleanup()

    def test_failed_file_copy_removes_partial_target(self):
        source = self.sources / "source.txt"
        source.write_bytes(b"complete-source")

        def fail_after_partial_write(src, dst):
            Path(dst).write_bytes(b"partial")
            raise OSError("simulated disk full")

        with patch.object(main.shutil, "copy2", side_effect=fail_after_partial_write):
            with self.assertRaises(OSError):
                main.transfer([source], self.destination, "copy")

        self.assertFalse((self.destination / "source.txt").exists())

    def test_failed_directory_copy_removes_partial_tree(self):
        source = self.sources / "folder"
        source.mkdir()
        (source / "source.txt").write_text("source")

        def fail_after_partial_write(src, dst, **kwargs):
            target = Path(dst)
            target.mkdir(exist_ok=True)
            (target / "partial.txt").write_text("partial")
            raise OSError("simulated disk full")

        with patch.object(main.shutil, "copytree", side_effect=fail_after_partial_write):
            with self.assertRaises(OSError):
                main.transfer([source], self.destination, "copy")

        self.assertFalse((self.destination / "folder").exists())

    def test_copy_does_not_overwrite_file_created_during_name_choice(self):
        source = self.sources / "source.txt"
        source.write_bytes(b"source")
        original_unique_destination = main.unique_destination

        def create_competing_file(target, *args, **kwargs):
            candidate = original_unique_destination(target, *args, **kwargs)
            candidate.write_bytes(b"other-app-data")
            return candidate

        with patch.object(main, "unique_destination", side_effect=create_competing_file):
            with self.assertRaises(FileExistsError):
                main.transfer([source], self.destination, "copy")

        self.assertEqual((self.destination / "source.txt").read_bytes(), b"other-app-data")

    def test_partial_cut_reports_completed_paths(self):
        first = self.sources / "a.txt"
        second = self.sources / "b.txt"
        first.write_text("a")
        second.write_text("b")
        real_rename = main.os.rename
        calls = 0

        def fail_on_second_rename(src, dst):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("simulated second-item failure")
            return real_rename(src, dst)

        with patch.object(main.os, "rename", side_effect=fail_on_second_rename):
            with self.assertRaises(OSError) as caught:
                main.transfer([first, second], self.destination, "cut")

        self.assertEqual(caught.exception.completed, [self.destination / "a.txt"])
        self.assertFalse(first.exists())
        self.assertTrue(second.exists())

    def test_cross_device_directory_cut_copy_failure_removes_partial_target(self):
        source = self.sources / "folder"
        source.mkdir()
        (source / "source.txt").write_text("source")

        def fail_after_partial_write(src, dst, **kwargs):
            target = Path(dst)
            target.mkdir(exist_ok=True)
            (target / "partial.txt").write_text("partial")
            raise OSError("simulated disk full")

        with patch.object(main.os, "rename", side_effect=OSError(errno.EXDEV, "cross-device")):
            with patch.object(main.shutil, "copytree", side_effect=fail_after_partial_write):
                with self.assertRaises(OSError):
                    main.transfer([source], self.destination, "cut")

        self.assertTrue((source / "source.txt").exists())
        self.assertFalse((self.destination / "folder").exists())

    def test_cross_device_cut_source_cleanup_failure_keeps_complete_target(self):
        source = self.sources / "folder"
        source.mkdir()
        (source / "source.txt").write_text("source")

        with patch.object(main.os, "rename", side_effect=OSError(errno.EXDEV, "cross-device")):
            with patch.object(main.shutil, "rmtree", side_effect=OSError("source cleanup failed")):
                with self.assertRaises(OSError):
                    main.transfer([source], self.destination, "cut")

        self.assertEqual((self.destination / "folder" / "source.txt").read_text(), "source")
        self.assertTrue((source / "source.txt").exists())

    def test_file_copy_preserves_content(self):
        source = self.sources / "source.txt"
        source.write_bytes(b"complete-source")

        copied = main.transfer([source], self.destination, "copy")

        self.assertEqual(copied[0].read_bytes(), b"complete-source")
        self.assertEqual(source.read_bytes(), b"complete-source")

    def test_directory_copy_includes_nested_files(self):
        source = self.sources / "folder"
        nested = source / "nested"
        nested.mkdir(parents=True)
        (nested / "source.txt").write_text("source")

        copied = main.transfer([source], self.destination, "copy")

        self.assertEqual((copied[0] / "nested" / "source.txt").read_text(), "source")

    def test_cancelled_copy_does_not_create_target(self):
        source = self.sources / "source.txt"
        source.write_text("source")
        cancelled = threading.Event()
        cancelled.set()

        with self.assertRaises(main.OperationCancelled):
            main.transfer(
                [source], self.destination, "copy", cancel_event=cancelled
            )

        self.assertTrue(source.exists())
        self.assertFalse((self.destination / "source.txt").exists())

    def test_cancelled_global_read_stops_before_copying(self):
        handle = main._global_buffer(b"content")
        cancelled = threading.Event()
        cancelled.set()
        output = tempfile.SpooledTemporaryFile()
        try:
            with self.assertRaises(main.OperationCancelled):
                main._write_global(handle, output, cancel_event=cancelled)
            self.assertEqual(output.tell(), 0)
        finally:
            output.close()
            main._KERNEL32.GlobalFree(handle)

    def test_collision_numbering_uses_source_type(self):
        collision = self.root / "report.pdf"
        collision.mkdir()

        candidate = main.unique_destination(collision, is_dir=False)

        self.assertEqual(candidate.name, "report (1).pdf")


class ListingTests(unittest.TestCase):
    def test_listing_reports_entries_whose_metadata_cannot_be_read(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)

            class Item:
                def __init__(self, name, fails):
                    self.name = name
                    self.path = str(root / name)
                    self.fails = fails

                def is_dir(self):
                    return False

                def stat(self):
                    if self.fails:
                        raise OSError("simulated unreadable entry")
                    return SimpleNamespace(st_size=3, st_mtime=0.0)

            class Scan:
                def __enter__(self):
                    return iter((Item("good.txt", False), Item("bad.txt", True)))

                def __exit__(self, *args):
                    return None

            with patch.object(main.os, "scandir", return_value=Scan()):
                entries, skipped = main.list_entries(root)

        self.assertEqual([entry.name for entry in entries], ["good.txt"])
        self.assertEqual(skipped, 1)


class RefreshTests(unittest.TestCase):
    def setUp(self):
        self.refresh_patch = patch.object(main.FilePane, "refresh", lambda pane: None)
        self.refresh_patch.start()
        self.app = main.FourPaneExplorer(Path("nonexistent-refresh-test-state.json"))
        self.app.refresh_all = lambda: None
        self.app.withdraw()
        self.app.update()
        self.refresh_patch.stop()

    def tearDown(self):
        for callback in self.app.tk.call("after", "info"):
            self.app.after_cancel(callback)
        self.app.destroy()

    def test_refresh_scans_off_the_ui_thread_and_applies_results(self):
        pane = self.app.active_pane
        scan_threads = []
        entry = main.Entry(Path("result.txt"), "result.txt", False, 1, 0.0, "TXT 文件")

        def scan(*args):
            scan_threads.append(threading.get_ident())
            return [entry], 0

        with patch.object(main, "list_entries", side_effect=scan):
            pane.refresh()
            deadline = time.monotonic() + 2

            def poll():
                if pane.entries or time.monotonic() >= deadline:
                    self.app.quit()
                else:
                    self.app.after(10, poll)

            self.app.after(10, poll)
            self.app.mainloop()

        self.assertEqual(len(scan_threads), 1)
        self.assertNotEqual(scan_threads[0], threading.get_ident())
        self.assertEqual([item.name for item in pane.entries.values()], ["result.txt"])

    def test_refresh_unexpected_error_releases_pending_state(self):
        pane = self.app.active_pane

        def scan(*args):
            raise ValueError("simulated unexpected scan error")

        with patch.object(threading, "excepthook", lambda args: None):
            with patch.object(main, "list_entries", side_effect=scan):
                pane.refresh()
                deadline = time.monotonic() + 2

                def poll():
                    if "刷新失败" in pane.status_var.get() or time.monotonic() >= deadline:
                        self.app.quit()
                    else:
                        self.app.after(10, poll)

                self.app.after(10, poll)
                self.app.mainloop()

        self.assertIn("simulated unexpected scan error", pane.status_var.get())
        self.assertFalse(pane.refresh_pending)

    def test_stale_refresh_result_does_not_replace_current_listing(self):
        pane = self.app.active_pane
        entry = main.Entry(Path("stale.txt"), "stale.txt", False, 1, 0.0, "TXT 文件")
        pane.refresh_generation = 2
        pane.refresh_pending = True

        pane._refresh_succeeded(
            1,
            pane.current_dir,
            pane.sort_column,
            pane.descending,
            [entry],
            0,
        )

        self.assertEqual(list(pane.entries), [])
        self.assertFalse(pane.refresh_pending)


class AppTests(unittest.TestCase):
    def setUp(self):
        self.scan_patch = patch.object(main, "list_entries", return_value=([], 0))
        self.scan_patch.start()
        self.mutation_patches = [
            patch.object(main, "recycle"),
            patch.object(main, "rename_path"),
            patch.object(main, "create_folder"),
        ]
        for mutation_patch in self.mutation_patches:
            mutation_patch.start()
        self.refresh_patch = patch.object(main.FilePane, "refresh", lambda pane: None)
        self.refresh_patch.start()
        self.app = main.FourPaneExplorer(Path("nonexistent-test-state.json"))
        self.app.withdraw()
        self.app.update()
        self.app.operation_running = True

    def tearDown(self):
        for callback in self.app.tk.call("after", "info"):
            self.app.after_cancel(callback)
        self.app.destroy()
        self.scan_patch.stop()
        self.refresh_patch.stop()
        for mutation_patch in self.mutation_patches:
            mutation_patch.stop()

    def test_rename_waits_for_background_operation(self):
        pane = self.app.active_pane
        with patch.object(pane, "selected_paths", return_value=[Path("main.py")]):
            with patch.object(main.simpledialog, "askstring", return_value=None) as dialog:
                result = self.app.rename_selected()

        self.assertEqual(result, "break")
        dialog.assert_not_called()

    def test_new_folder_waits_for_background_operation(self):
        with patch.object(main.simpledialog, "askstring", return_value=None) as dialog:
            result = self.app.new_folder()

        self.assertEqual(result, "break")
        dialog.assert_not_called()

    def test_delete_waits_for_background_operation(self):
        pane = self.app.active_pane
        with patch.object(pane, "selected_paths", return_value=[Path("main.py")]):
            with patch.object(main.messagebox, "askyesno", return_value=False) as confirmation:
                result = self.app.delete_selected()

        self.assertEqual(result, "break")
        confirmation.assert_not_called()

    def test_cancel_requests_background_operation_to_stop(self):
        self.app.cancel_operation()

        self.assertTrue(self.app.cancel_requested.is_set())

    def test_close_stays_open_when_state_save_fails(self):
        self.app.operation_running = False
        with patch.object(self.app, "save_current_state", side_effect=OSError("disk full")):
            with patch.object(main.messagebox, "showwarning"):
                with patch.object(self.app, "destroy") as destroy:
                    self.app.close()

        destroy.assert_not_called()


if __name__ == "__main__":
    unittest.main()
