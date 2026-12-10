import copy
import io
import os
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import pandas as pd
from PIL import Image

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import build
import config_manager
import engine
import main
import state_manager
import updater
import version


def _make_patch(val, size=(240, 160)):
    """Creates a synthetic grayscale PIL Image filled with intensity `val`."""
    return Image.new("L", size, color=int(val))


class TestOtpModeAndGuards(unittest.TestCase):
    def setUp(self):
        engine.reset_abort()

    def tearDown(self):
        engine.reset_abort()

    def test_timings_and_otp_guard_defaults_and_fallbacks(self):
        t_defaults = config_manager.get_timings_settings({})
        self.assertEqual(t_defaults["otp_start_countdown_seconds"], 3.0)
        self.assertEqual(t_defaults["otp_window_open_seconds"], 1.5)
        self.assertEqual(t_defaults["otp_search_modal_seconds"], 1.5)
        self.assertEqual(t_defaults["otp_input_focus_delay_seconds"], 0.3)
        self.assertEqual(t_defaults["otp_post_paste_delay_seconds"], 0.5)
        self.assertEqual(t_defaults["otp_query_wait_seconds"], 2.5)
        self.assertEqual(t_defaults["otp_modal_close_timeout_seconds"], 3.0)
        self.assertEqual(t_defaults["otp_post_select_delay_seconds"], 1.5)
        self.assertEqual(t_defaults["otp_reason_focus_seconds"], 1.0)
        self.assertEqual(t_defaults["otp_enter_delay_seconds"], 0.4)
        self.assertEqual(t_defaults["otp_between_complaints_seconds"], 1.5)

        malformed_cfg = {
            "timings": {
                "otp_query_wait_seconds": "invalid",
                "otp_post_paste_delay_seconds": None,
                "otp_enter_delay_seconds": True,
                "otp_modal_close_timeout_seconds": -5,
                "otp_start_countdown_seconds": 0,
                "otp_between_complaints_seconds": -2,
            },
            "settings": {
                "otp_verify_screen_transitions": "false",
                "otp_screen_diff_threshold": 9.9,
            },
        }
        t_clean = config_manager.get_timings_settings(malformed_cfg)
        self.assertEqual(t_clean["otp_query_wait_seconds"], 2.5)
        self.assertEqual(t_clean["otp_post_paste_delay_seconds"], 0.5)
        self.assertEqual(t_clean["otp_enter_delay_seconds"], 0.4)
        self.assertEqual(t_clean["otp_modal_close_timeout_seconds"], 3.0)
        self.assertEqual(t_clean["otp_start_countdown_seconds"], 0.0)
        self.assertEqual(t_clean["otp_between_complaints_seconds"], 1.5)

        g_clean = config_manager.get_otp_guard_settings(malformed_cfg)
        self.assertFalse(g_clean["otp_verify_screen_transitions"])
        self.assertEqual(g_clean["otp_screen_diff_threshold"], 0.03)

    def test_sanitize_otp_complaint_inputs(self):
        raw = "COMPLAINT_NO, 282634716.0  282634892, #REF! 282634716 282635000.00 #N/A"
        valid, invalid, dupes = main.sanitize_otp_complaint_inputs(raw)
        self.assertEqual(valid, ["282634716", "282634892", "282635000"])
        self.assertEqual(invalid, ["COMPLAINT_NO", "#REF!", "#N/A"])
        self.assertEqual(dupes, ["282634716"])

    def test_capture_region_patch_clamps_to_screen_bounds(self):
        captured_bboxes = []

        def fake_grab(bbox=None, all_screens=True):
            captured_bboxes.append(bbox)
            w = max(1, bbox[2] - bbox[0])
            h = max(1, bbox[3] - bbox[1])
            return Image.new("RGB", (w, h), color=(120, 120, 120))

        with patch("engine.pyautogui.size", return_value=(1366, 768)), patch(
            "engine.ImageGrab.grab", side_effect=fake_grab
        ):
            p_top_left = engine._capture_region_patch(10, 5, half_w=120, half_h=80)
            p_bottom_right = engine._capture_region_patch(1360, 765, half_w=120, half_h=80)

        self.assertIsNotNone(p_top_left)
        self.assertIsNotNone(p_bottom_right)
        self.assertEqual(len(captured_bboxes), 2)
        for left, top, right, bottom in captured_bboxes:
            self.assertGreaterEqual(left, 0)
            self.assertGreaterEqual(top, 0)
            self.assertLessEqual(right, 1366)
            self.assertLessEqual(bottom, 768)
            self.assertGreater(right, left)
            self.assertGreater(bottom, top)

    def test_verify_erp_foreground_edge_ie_and_java_compatibility(self):
        expected_ctx = {
            "hwnd": 101,
            "pid": 4000,
            "process_name": "msedge.exe",
            "title": "Oracle Applications - Edge",
            "is_console": False,
        }

        # 1. Child Java Applet LOV window with different PID (jp2launcher.exe) -> ALLOWED
        java_child_ctx = {
            "hwnd": 202,
            "pid": 5555,
            "process_name": "jp2launcher.exe",
            "title": "Complaints",
            "is_console": False,
        }
        with patch("engine.win32gui", object()), patch("engine.win32process", object()), patch(
            "engine.capture_foreground_window_context", return_value=java_child_ctx
        ):
            ok, msg = engine.verify_erp_foreground(expected_ctx)
            self.assertTrue(ok, msg)

        # 2. Oracle Forms title match with unknown process name -> ALLOWED
        title_match_ctx = {
            "hwnd": 203,
            "pid": 6666,
            "process_name": "custom_host.exe",
            "title": "Oracle Forms Runtime",
            "is_console": False,
        }
        with patch("engine.win32gui", object()), patch("engine.win32process", object()), patch(
            "engine.capture_foreground_window_context", return_value=title_match_ctx
        ):
            ok, msg = engine.verify_erp_foreground(expected_ctx)
            self.assertTrue(ok, msg)

        # 3. Focus shifted to our CLI Console -> REJECTED
        console_ctx = {
            "hwnd": 303,
            "pid": 7777,
            "process_name": "powershell.exe",
            "title": "Windows PowerShell",
            "is_console": True,
        }
        with patch("engine.win32gui", object()), patch("engine.win32process", object()), patch(
            "engine.capture_foreground_window_context", return_value=console_ctx
        ):
            ok, msg = engine.verify_erp_foreground(expected_ctx)
            self.assertFalse(ok)
            self.assertIn("console", msg.lower())

        # 4. Focus shifted to File Explorer -> REJECTED
        explorer_ctx = {
            "hwnd": 404,
            "pid": 8888,
            "process_name": "explorer.exe",
            "title": "File Explorer",
            "is_console": False,
        }
        with patch("engine.win32gui", object()), patch("engine.win32process", object()), patch(
            "engine.capture_foreground_window_context", return_value=explorer_ctx
        ):
            ok, msg = engine.verify_erp_foreground(expected_ctx)
            self.assertFalse(ok)
            self.assertIn("lost focus", msg.lower())

    def test_generate_otp_happy_path_sequence_and_timings(self):
        # Sequence of synthetic patches returned by _capture_region_patch:
        # 1. main_screen_search_btn_patch (val=20)
        # 2. Step 1 poll at search_btn -> changed to OTP sub-window (val=80)
        # 3. Step 2 baseline subwindow_center_patch at input_pt (val=80)
        # 4. Step 2 baseline subwindow_reason_patch at reason_btn (val=90)
        # 5. Step 2 poll at input_pt -> changed to Complaint LOV open (val=160)
        # 6. Step 4 pre_enter2_lov_patch at input_pt (val=160)
        # 7. Step 4A poll at input_pt -> LOV closed back to subwindow (val=80)
        # 8. Step 4B poll at reason_btn -> matches subwindow_reason_patch (val=90)
        # 9. Step 5 pre_reason_center_patch at input_pt (val=80)
        # 10. Step 5 poll at input_pt -> Reason LOV opened (val=200)
        # 11. Step 6 poll at search_btn -> restored to main_screen_search_btn_patch (val=20)
        patches = [
            _make_patch(20),
            _make_patch(80),
            _make_patch(80),
            _make_patch(90),
            _make_patch(160),
            _make_patch(160),
            _make_patch(80),
            _make_patch(90),
            _make_patch(80),
            _make_patch(200),
            _make_patch(20),
        ]

        events = []
        sleeps = []

        def fake_sleep(sec, poll_interval=0.05):
            sleeps.append(round(float(sec), 2))
            events.append(("sleep", round(float(sec), 2)))
            return False

        cfg = config_manager.DEFAULT_CONFIG

        with patch("engine._capture_region_patch", side_effect=patches), patch(
            "engine.sleep_interruptible", side_effect=fake_sleep
        ), patch("engine.verify_erp_foreground", return_value=(True, "")), patch(
            "engine.pyautogui.click", side_effect=lambda x, y: events.append(("click", x, y))
        ), patch(
            "engine.pyautogui.doubleClick", side_effect=lambda x, y: events.append(("doubleClick", x, y))
        ), patch(
            "engine.pyautogui.hotkey", side_effect=lambda *k: events.append(("hotkey", k))
        ), patch(
            "engine.pyautogui.press", side_effect=lambda k: events.append(("press", k))
        ), patch(
            "engine.pyperclip.copy", side_effect=lambda v: events.append(("copy", v))
        ):
            ok, msg = engine.generate_otp("282634716", config=cfg)

        self.assertTrue(ok, msg)
        self.assertIn("282634716", msg)

        # Verify key ordering: paste -> post_paste_delay (0.5) -> Enter #1 -> query_wait (2.5) -> Enter #2
        action_only = [e for e in events if e[0] != "sleep"]
        self.assertEqual(
            action_only,
            [
                ("click", 200, 200),       # Step 1: Add
                ("click", 350, 250),       # Step 2: Complaint 3-dots
                ("doubleClick", 500, 300), # Step 3: Search input
                ("copy", "282634716"),
                ("hotkey", ("ctrl", "v")),
                ("press", "enter"),        # Step 4: Enter #1 (query)
                ("press", "enter"),        # Step 4: Enter #2 (select/close)
                ("click", 350, 350),       # Step 5: Reason focus click
                ("click", 350, 350),       # Step 5: Reason activate click
                ("press", "enter"),        # Step 6: Enter 1/4
                ("press", "enter"),        # Step 6: Enter 2/4
                ("press", "enter"),        # Step 6: Enter 3/4
                ("press", "enter"),        # Step 6: Enter 4/4
            ],
        )
        self.assertIn(2.5, sleeps)  # otp_query_wait_seconds
        self.assertIn(0.5, sleeps)  # otp_post_paste_delay_seconds
        self.assertEqual(sleeps.count(0.4), 4)  # 4x otp_enter_delay_seconds in Step 6

    def test_generate_otp_halts_when_complaint_lov_stays_stuck_at_step4(self):
        # Step 1 & 2 succeed, but after Enter #2 the patch at input_pt stays at val=160 (stuck LOV!)
        patches = [
            _make_patch(20),   # main_screen_search_btn_patch
            _make_patch(80),   # Step 1 changed
            _make_patch(80),   # subwindow_center_patch
            _make_patch(90),   # subwindow_reason_patch
            _make_patch(160),  # Step 2 Complaint LOV opened
            _make_patch(160),  # Step 4 pre_enter2_lov_patch
            _make_patch(160),  # Step 4A poll: still 160 (stuck!)
            _make_patch(160),  # Step 4A poll: still 160 (stuck!)
        ]

        clicks = []
        presses = []

        # Force timeout loop in _wait_for_region_change to expire after 1 poll
        clock = [0.0]

        def fake_monotonic():
            clock[0] += 2.0
            return clock[0]

        with patch("engine._capture_region_patch", side_effect=patches), patch(
            "engine.time.monotonic", side_effect=fake_monotonic
        ), patch("engine.sleep_interruptible", return_value=False), patch(
            "engine.verify_erp_foreground", return_value=(True, "")
        ), patch(
            "engine.pyautogui.click", side_effect=lambda x, y: clicks.append((x, y))
        ), patch(
            "engine.pyautogui.doubleClick"
        ), patch(
            "engine.pyautogui.hotkey"
        ), patch(
            "engine.pyautogui.press", side_effect=lambda k: presses.append(k)
        ), patch(
            "engine.pyperclip.copy"
        ):
            ok, msg = engine.generate_otp("282634716", config=config_manager.DEFAULT_CONFIG)

        self.assertFalse(ok)
        self.assertIn("Step 4/6", msg)
        # Must NOT have clicked Reason 3-dots (350, 350) or pressed Step 6 Enter x4
        self.assertNotIn((350, 350), clicks)
        self.assertEqual(len(presses), 2)  # Only Enter #1 and Enter #2 from Step 4

    def test_generate_otp_halts_when_oracle_alert_blocks_reason_lov_at_step5(self):
        # Step 1, 2, 4A, 4B succeed, but Step 5 double-tap on Reason 3-dots fails to open Reason LOV (patch stays 80)
        patches = [
            _make_patch(20),   # main_screen_search_btn_patch
            _make_patch(80),   # Step 1 changed
            _make_patch(80),   # subwindow_center_patch
            _make_patch(90),   # subwindow_reason_patch
            _make_patch(160),  # Step 2 Complaint LOV opened
            _make_patch(160),  # Step 4 pre_enter2_lov_patch
            _make_patch(80),   # Step 4A LOV closed
            _make_patch(90),   # Step 4B sub-window reason btn visible
            _make_patch(80),   # Step 5 pre_reason_center_patch
            _make_patch(80),   # Step 5 poll: unchanged (blocked by alert!)
            _make_patch(80),   # Step 5 poll: unchanged
        ]

        presses = []
        clock = [0.0]

        def fake_monotonic():
            clock[0] += 1.5
            return clock[0]

        with patch("engine._capture_region_patch", side_effect=patches), patch(
            "engine.time.monotonic", side_effect=fake_monotonic
        ), patch("engine.sleep_interruptible", return_value=False), patch(
            "engine.verify_erp_foreground", return_value=(True, "")
        ), patch("engine.pyautogui.click"), patch("engine.pyautogui.doubleClick"), patch(
            "engine.pyautogui.hotkey"
        ), patch(
            "engine.pyautogui.press", side_effect=lambda k: presses.append(k)
        ), patch(
            "engine.pyperclip.copy"
        ):
            ok, msg = engine.generate_otp("282634716", config=config_manager.DEFAULT_CONFIG)

        self.assertFalse(ok)
        self.assertIn("Step 5/6", msg)
        # Step 6 Enter x4 must NEVER have fired!
        self.assertEqual(len(presses), 2)

    def test_sleep_interruptible_aborts_immediately_on_esc(self):
        engine._ABORT_REQUESTED = True
        start = time.monotonic()
        aborted = engine.sleep_interruptible(5.0)
        elapsed = time.monotonic() - start
        self.assertTrue(aborted)
        self.assertLess(elapsed, 0.25)

    def test_run_otp_mode_halts_batch_and_prints_remaining_ids(self):
        called_ids = []

        def fake_generate_otp(num, cfg, expected_fg=None):
            called_ids.append(num)
            if num == "1002":
                return False, "Halted at Step 4/6 for #1002: Complaint Search LOV stayed open."
            return True, f"OTP generated successfully for complaint #{num}"

        with tempfile.TemporaryDirectory() as tmpdir:
            cfg = copy.deepcopy(config_manager.DEFAULT_CONFIG)
            cfg["settings"]["database_file"] = os.path.join(tmpdir, "complaints_state.db")

            buf = io.StringIO()
            with patch(
                "builtins.input",
                side_effect=["2", "COMPLAINT_NO, 1001.0, 1002, 1003, 1004, 1002", "q", "q"],
            ), patch("main.engine.generate_otp", side_effect=fake_generate_otp), patch(
                "main.engine.sleep_interruptible", return_value=False
            ), patch(
                "main.engine.capture_foreground_window_context",
                return_value={"hwnd": 1, "pid": 999, "process_name": "msedge.exe", "title": "Oracle", "is_console": False},
            ), patch(
                "main._play_otp_alert_chime"
            ) as mock_chime, redirect_stdout(
                buf
            ):
                main.run_otp_mode(cfg)

            output = buf.getvalue()
            # Only 1001 and 1002 should have been attempted; 1003 and 1004 must NOT run after 1002 halts
            self.assertEqual(called_ids, ["1001", "1002"])
            mock_chime.assert_called_once()
            self.assertIn("OTP BATCH EXECUTION SUMMARY (HALTED)", output)
            self.assertIn("1002 1003 1004", output)
            # 1001 succeeded so it is persisted in otp_history; 1002 halted so it is not
            self.assertEqual(state_manager.get_otp_processed_complaints(cfg), {"1001"})

    def test_run_otp_mode_halts_if_console_still_focused_after_countdown(self):
        called_ids = []
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg = copy.deepcopy(config_manager.DEFAULT_CONFIG)
            cfg["settings"]["database_file"] = os.path.join(tmpdir, "complaints_state.db")

            buf = io.StringIO()
            with patch("builtins.input", side_effect=["2", "2001 2002", "q", "q"]), patch(
                "main.engine.generate_otp", side_effect=lambda n, c, **kw: called_ids.append(n)
            ), patch("main.engine.sleep_interruptible", return_value=False), patch(
                "main.engine.capture_foreground_window_context",
                return_value={
                    "hwnd": 10,
                    "pid": os.getpid(),
                    "process_name": "powershell.exe",
                    "title": "Windows PowerShell",
                    "is_console": True,
                },
            ), patch("main._play_otp_alert_chime") as mock_chime, redirect_stdout(buf):
                main.run_otp_mode(cfg)

            output = buf.getvalue()
            self.assertEqual(called_ids, [])
            mock_chime.assert_called_once()
            self.assertIn("2001 2002", output)

    def test_otp_batch_config_defaults_and_fallbacks(self):
        defaults = config_manager.get_otp_batch_settings({})
        self.assertEqual(defaults["input_path"], "")
        self.assertEqual(defaults["file_patterns"], ["complaint_pending*.csv", "complaint_pending*.xlsx"])
        self.assertEqual(defaults["complaint_column"], "Complaint No")
        self.assertEqual(defaults["status_column"], "Comp Working Status")
        self.assertEqual(defaults["target_status"], "COMPLETED")

        malformed = {
            "otp_batch": {
                "input_path": None,
                "file_patterns": ["", None, True],
                "complaint_column": "   ",
                "status_column": 123,
                "target_status": None,
            }
        }
        cleaned = config_manager.get_otp_batch_settings(malformed)
        self.assertEqual(cleaned["input_path"], "")
        self.assertEqual(cleaned["file_patterns"], ["complaint_pending*.csv", "complaint_pending*.xlsx"])
        self.assertEqual(cleaned["complaint_column"], "Complaint No")
        self.assertEqual(cleaned["status_column"], "123")
        self.assertEqual(cleaned["target_status"], "COMPLETED")

    def test_state_manager_otp_history_isolation_and_safe_reset(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "complaints_state.db")
            cfg = copy.deepcopy(config_manager.DEFAULT_CONFIG)
            cfg["settings"]["database_file"] = db_path

            # Seed existing download/print record in complaints table
            state_manager.mark_complaint_downloaded(db_path, "9001", technician="Ali", file_path="Today_Complaints/Ali/9001.pdf")
            state_manager.mark_complaint_printed(db_path, "9001", file_path="Today_Complaints/Ali/9001.pdf", printer_name="HP")

            # Seed OTP history using both direct db_path string and config dict
            state_manager.mark_otp_generated(db_path, "3001", source="AUTO", source_file="Complaint_pending.csv")
            state_manager.mark_otp_skipped(cfg, "3002", source="AUTO", source_file="Complaint_pending.csv")
            state_manager.mark_otp_generated(cfg, "3003", source="MANUAL", source_file="MANUAL_PASTE")

            self.assertEqual(state_manager.get_otp_processed_complaints(db_path), {"3001", "3002", "3003"})
            self.assertEqual(
                state_manager.get_otp_status_counts(cfg),
                {"TOTAL": 3, "GENERATED": 2, "SKIPPED": 1},
            )

            backup_path, cleared = state_manager.reset_otp_history_safe(cfg)
            self.assertIsNotNone(backup_path)
            self.assertTrue(os.path.isfile(backup_path))
            self.assertEqual(cleared, 3)
            self.assertEqual(state_manager.get_otp_processed_complaints(db_path), set())
            self.assertEqual(state_manager.get_otp_status_counts(db_path), {"TOTAL": 0, "GENERATED": 0, "SKIPPED": 0})
            # Verify complaints download/print table was NOT touched
            self.assertEqual(state_manager.load_printed_complaints(db_path), {"9001"})

    def test_discover_otp_pending_file_picks_newest_and_ignores_temp_lock(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            older_xlsx = os.path.join(tmpdir, "complaint_pending.xlsx")
            newer_csv = os.path.join(tmpdir, "Complaint_pending10DEC26_052543PM.csv")
            temp_lock = os.path.join(tmpdir, "~$complaint_pending.xlsx")

            with open(older_xlsx, "wb") as f:
                f.write(b"old")
            with open(newer_csv, "w", encoding="utf-8-sig") as f:
                f.write("Complaint No,Comp Working Status\n")
            with open(temp_lock, "wb") as f:
                f.write(b"lock")

            now = time.time()
            os.utime(older_xlsx, (now - 120, now - 120))
            os.utime(newer_csv, (now - 10, now - 10))
            os.utime(temp_lock, (now, now))

            selected, count = main.discover_otp_pending_file(config_manager.DEFAULT_CONFIG, base_dir=tmpdir)
            self.assertEqual(selected, os.path.abspath(newer_csv))
            self.assertEqual(count, 2)

            explicit_cfg = copy.deepcopy(config_manager.DEFAULT_CONFIG)
            explicit_cfg["otp_batch"]["input_path"] = "complaint_pending.xlsx"
            selected_exp, count_exp = main.discover_otp_pending_file(explicit_cfg, base_dir=tmpdir)
            self.assertEqual(selected_exp, os.path.abspath(older_xlsx))
            self.assertEqual(count_exp, 1)

    def test_load_and_validate_otp_pending_csv_and_xlsx(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = os.path.join(tmpdir, "Complaint_pending10DEC26_052543PM.csv")
            csv_content = (
                "Complaint No,Comp Working Status\n"
                "282634716.0, COMPLETED \n"
                "282634800,PENDING\n"
                "282634800.0,completed\n"
                "#REF!,COMPLETED\n"
                ",COMPLETED\n"
                "282634716,Completed\n"
                "282634999,CANCELLED\n"
            )
            with open(csv_path, "w", encoding="utf-8-sig") as f:
                f.write(csv_content)

            complaints, summary = main.load_and_validate_otp_pending_file(csv_path)
            self.assertEqual(complaints, ["282634716", "282634800"])
            self.assertEqual(summary["total_rows"], 7)
            self.assertEqual(summary["matched_records"], 2)
            self.assertEqual(summary["empty_rows"], 1)
            self.assertEqual(summary["invalid_rows"], 1)
            self.assertEqual(summary["non_matching_status_rows"], 2)
            self.assertEqual(summary["duplicate_rows"], 1)

            xlsx_path = os.path.join(tmpdir, "complaint_pending.xlsx")
            df = pd.DataFrame(
                {
                    "Complaint No": ["4001.0", "4002", "4003"],
                    "Comp Working Status": ["COMPLETED", "PENDING", "completed"],
                }
            )
            df.to_excel(xlsx_path, index=False)
            xlsx_complaints, xlsx_summary = main.load_and_validate_otp_pending_file(xlsx_path)
            self.assertEqual(xlsx_complaints, ["4001", "4003"])
            self.assertEqual(xlsx_summary["non_matching_status_rows"], 1)

    def test_run_otp_auto_mode_skips_db_processed_and_records_new(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "complaints_state.db")
            csv_path = os.path.join(tmpdir, "Complaint_pending10DEC26_052543PM.csv")
            with open(csv_path, "w", encoding="utf-8-sig") as f:
                f.write(
                    "Complaint No,Comp Working Status\n"
                    "5001,COMPLETED\n"
                    "5002,COMPLETED\n"
                    "5003,PENDING\n"
                    "5004,COMPLETED\n"
                )

            cfg = copy.deepcopy(config_manager.DEFAULT_CONFIG)
            cfg["settings"]["database_file"] = db_path
            state_manager.mark_otp_generated(cfg, "5001", source="AUTO", source_file="old.csv")
            state_manager.mark_otp_skipped(cfg, "5002", source="AUTO", source_file="old.csv")

            called_ids = []

            def fake_generate_otp(num, c, expected_fg=None):
                called_ids.append(num)
                return True, f"OTP generated successfully for complaint #{num}"

            buf = io.StringIO()
            with patch("main.config_manager.get_base_dir", return_value=tmpdir), patch(
                "builtins.input", side_effect=["1", "", "q"]
            ), patch("main.engine.generate_otp", side_effect=fake_generate_otp), patch(
                "main.engine.sleep_interruptible", return_value=False
            ), patch(
                "main.engine.capture_foreground_window_context",
                return_value={"hwnd": 1, "pid": 999, "process_name": "msedge.exe", "title": "Oracle", "is_console": False},
            ), redirect_stdout(buf):
                main.run_otp_mode(cfg)

            self.assertEqual(called_ids, ["5004"])
            self.assertEqual(state_manager.get_otp_processed_complaints(cfg), {"5001", "5002", "5004"})
            self.assertIn("OTP BATCH EXECUTION SUMMARY (COMPLETED)", buf.getvalue())

    def test_run_otp_auto_mode_halt_recovery_retry_skip_mark_and_stop(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "complaints_state.db")
            csv_path = os.path.join(tmpdir, "Complaint_pending10DEC26_052543PM.csv")
            with open(csv_path, "w", encoding="utf-8-sig") as f:
                f.write(
                    "Complaint No,Comp Working Status\n"
                    "6001,COMPLETED\n"
                    "6002,COMPLETED\n"
                    "6003,COMPLETED\n"
                    "6004,COMPLETED\n"
                    "6005,COMPLETED\n"
                )

            cfg = copy.deepcopy(config_manager.DEFAULT_CONFIG)
            cfg["settings"]["database_file"] = db_path

            attempts = []

            def fake_generate_otp(num, c, expected_fg=None):
                attempts.append(num)
                if num == "6001" and attempts.count("6001") == 1:
                    return False, "Halted at Step 4/6 for #6001: ERP lagged."
                if num in ("6002", "6003", "6004"):
                    return False, f"Halted at Step 5/6 for #{num}: Alert popup."
                return True, f"OTP generated successfully for complaint #{num}"

            # Flow:
            # - Choose [1] Auto, press [ENTER] to start
            # - 6001 fails 1st time -> [R] Retry -> 6001 succeeds
            # - 6002 fails -> [S] Skip once (not saved to DB)
            # - 6003 fails -> [M] Mark handled (saved as SKIPPED in DB)
            # - 6004 fails -> [Q] Stop (prints Remaining: 6004 6005)
            # - [Q] Exit OTP menu
            inputs = ["1", "", "r", "s", "m", "q", "q"]
            buf = io.StringIO()
            with patch("main.config_manager.get_base_dir", return_value=tmpdir), patch(
                "builtins.input", side_effect=inputs
            ), patch("main.engine.generate_otp", side_effect=fake_generate_otp), patch(
                "main.engine.sleep_interruptible", return_value=False
            ), patch(
                "main.engine.capture_foreground_window_context",
                return_value={"hwnd": 1, "pid": 999, "process_name": "msedge.exe", "title": "Oracle", "is_console": False},
            ), patch("main._play_otp_alert_chime") as mock_chime, redirect_stdout(buf):
                main.run_otp_mode(cfg)

            output = buf.getvalue()
            self.assertEqual(attempts, ["6001", "6001", "6002", "6003", "6004"])
            self.assertEqual(mock_chime.call_count, 4)
            self.assertEqual(state_manager.get_otp_processed_complaints(cfg), {"6001", "6003"})
            self.assertEqual(state_manager.get_otp_status_counts(cfg), {"TOTAL": 2, "GENERATED": 1, "SKIPPED": 1})
            self.assertIn("OTP BATCH EXECUTION SUMMARY (HALTED)", output)
            self.assertIn("6004 6005", output)

    def test_run_otp_manual_mode_never_skips_and_records_to_db(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "complaints_state.db")
            cfg = copy.deepcopy(config_manager.DEFAULT_CONFIG)
            cfg["settings"]["database_file"] = db_path
            state_manager.mark_otp_generated(cfg, "7001", source="AUTO", source_file="pending.csv")

            called_ids = []

            def fake_generate_otp(num, c, expected_fg=None):
                called_ids.append(num)
                return True, f"OTP generated successfully for complaint #{num}"

            buf = io.StringIO()
            with patch("builtins.input", side_effect=["2", "7001 7002", "q", "q"]), patch(
                "main.engine.generate_otp", side_effect=fake_generate_otp
            ), patch("main.engine.sleep_interruptible", return_value=False), patch(
                "main.engine.capture_foreground_window_context",
                return_value={"hwnd": 1, "pid": 999, "process_name": "msedge.exe", "title": "Oracle", "is_console": False},
            ), redirect_stdout(buf):
                main.run_otp_mode(cfg)

            self.assertEqual(called_ids, ["7001", "7002"])
            self.assertEqual(state_manager.get_otp_processed_complaints(cfg), {"7001", "7002"})

    def test_run_otp_reset_history_via_submenu(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "complaints_state.db")
            cfg = copy.deepcopy(config_manager.DEFAULT_CONFIG)
            cfg["settings"]["database_file"] = db_path
            state_manager.mark_complaint_downloaded(cfg, "8888", technician="Ali", file_path="Today_Complaints/Ali/8888.pdf")
            state_manager.mark_otp_generated(cfg, "8001", source="AUTO", source_file="pending.csv")

            buf = io.StringIO()
            with patch("builtins.input", side_effect=["3", "y", "q"]), redirect_stdout(buf):
                main.run_otp_mode(cfg)

            self.assertEqual(state_manager.get_otp_processed_complaints(cfg), set())
            self.assertEqual(state_manager.get_completed_complaints(cfg), {"8888"})
            self.assertTrue(any(f.endswith(".db.bak") for f in os.listdir(tmpdir)))

    def test_updater_and_build_protect_complaint_pending_files(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            # 1. Verify updater.locate_staged_suite_root strips complaint_pending* files
            staged_root = os.path.join(tmpdir, "extracted", version.APP_NAME)
            os.makedirs(os.path.join(staged_root, "_internal"), exist_ok=True)
            with open(os.path.join(staged_root, f"{version.EXE_NAME}.exe"), "wb") as f:
                f.write(b"exe")
            for fname in ("complaint_pending.xlsx", "Complaint_pending10DEC26_052543PM.csv"):
                with open(os.path.join(staged_root, fname), "wb") as f:
                    f.write(b"dummy")

            resolved_staged = updater.locate_staged_suite_root(os.path.join(tmpdir, "extracted"))
            self.assertFalse(os.path.exists(os.path.join(resolved_staged, "complaint_pending.xlsx")))
            self.assertFalse(os.path.exists(os.path.join(resolved_staged, "Complaint_pending10DEC26_052543PM.csv")))

            # 2. Verify build._backup_runtime_data preserves complaint_pending* files
            suite_dir = os.path.join(tmpdir, "suite")
            backup_dir = os.path.join(tmpdir, "backup")
            os.makedirs(suite_dir, exist_ok=True)
            os.makedirs(backup_dir, exist_ok=True)
            for fname in ("complaint_pending.xlsx", "Complaint_pending10DEC26_052543PM.csv"):
                with open(os.path.join(suite_dir, fname), "wb") as f:
                    f.write(b"real-data")

            preserved = build._backup_runtime_data(suite_dir, backup_dir)
            self.assertIn("complaint_pending.xlsx", preserved)
            self.assertIn("Complaint_pending10DEC26_052543PM.csv", preserved)
            self.assertTrue(os.path.isfile(os.path.join(backup_dir, "complaint_pending.xlsx")))
            self.assertTrue(os.path.isfile(os.path.join(backup_dir, "Complaint_pending10DEC26_052543PM.csv")))


if __name__ == "__main__":
    unittest.main()
