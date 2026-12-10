# Changelog

All notable changes to **ERP_Automation_Suite** are documented in this file.

## [6.4.0] - 2026-12-10
### Added
- **Option `[4]` Auto Pending File Ingestion & Sub-Menu (`main.py`, `config_manager.py`, `config.json`)**:
  - Added sub-menu in `run_otp_mode`: `[1] Auto from Pending File`, `[2] Manual Paste Mode`, and `[3] Reset OTP History (Safe DB Backup)`.
  - Added `otp_batch` configuration section and `get_otp_batch_settings()` validator in `config_manager.py` / `config.json`.
  - Added `discover_otp_pending_file()`, `validate_otp_pending_dataframe()`, and `load_and_validate_otp_pending_file()` to auto-detect the newest `Complaint_pending*.csv` (UTF-8 BOM with fallback encodings) or `complaint_pending.xlsx` (ignoring `~$` lock files), strip `.0` suffixes, reject invalid/non-numeric IDs, filter rows where `Comp Working Status == COMPLETED` (trimmed, case-insensitive), and display a Pre-Flight Validation Summary.
  - Added inline halt recovery in Auto Mode (`[R]` Retry current ID, `[S]` Skip once for this run, `[M]` Mark handled permanently in DB, `[Q]` Stop & print copy-pasteable `Remaining IDs`).
- **Isolated SQLite `otp_history` State Management (`state_manager.py`)**:
  - Added `otp_history` table (`GENERATED` / `SKIPPED`, `source`, `source_file`, timestamps) and helpers `get_otp_processed_complaints`, `get_otp_status_counts`, `mark_otp_generated`, `mark_otp_skipped`, and `reset_otp_history_safe` (creates `.db.bak` snapshot and clears `otp_history` only without affecting `complaints` download/print state).
  - Auto Mode skips IDs already recorded in `otp_history`; Manual Paste Mode never auto-skips pasted IDs and records successful OTPs with `source='MANUAL'`.
- **Runtime Protection (`updater.py`, `build.py`)**:
  - Protected `complaint_pending.xlsx`, `complaint_pending.csv`, and timestamped `Complaint_pending*.csv`/`.xlsx` files in `PROTECTED_RUNTIME_ITEMS` / `locate_staged_suite_root` (`updater.py`) and `RUNTIME_PRESERVE_ITEMS` / `_backup_runtime_data` (`build.py`).
- **Tests (`test/test_otp_mode.py`)**:
  - Updated existing `run_otp_mode` tests for the new sub-menu and added 9 unit tests covering `otp_batch` config, `otp_history` isolation & safe reset, newest-file discovery, CSV/XLSX pre-flight validation, Auto Mode skip/resume & `[R]`/`[S]`/`[M]`/`[Q]` recovery, Manual Mode force-regeneration, and `updater.py`/`build.py` protection (47 total tests passing).

## [6.3.1] - 2026-11-26
### Fixed
- **Hardened Interactive OTP Generation Mode (`[4]`, `engine.py`, `main.py`, `config_manager.py`, `config.json`)**:
  - Split `otp_query_wait_seconds` (default `2.5` s) from `otp_enter_delay_seconds` (default `0.4` s) and moved all hardcoded OTP delays (`otp_start_countdown_seconds`, `otp_input_focus_delay_seconds`, `otp_post_paste_delay_seconds`, `otp_modal_close_timeout_seconds`, `otp_post_select_delay_seconds`, `otp_between_complaints_seconds`) into `config.json` (`timings`) with a type-safe `get_timings_settings()` validator.
  - Added `[ESC]`-responsive `sleep_interruptible()`, Edge IE Mode / Java Applet foreground window verification (`verify_erp_foreground`), and zero-calibration screen-bounds-clamped visual modal transition guards (`_wait_for_region_change`, `_wait_for_region_restore`) across all 6 OTP stages to prevent runaway clicking when Oracle Forms lags or displays an alert popup.
  - Added numeric input sanitization and deduplication (`sanitize_otp_complaint_inputs`) in `run_otp_mode()`, immediate batch halt with an audible alert chime on any failure, and a copy-pasteable summary of remaining complaint IDs.
  - Added 10 automated unit tests in `test/test_otp_mode.py` (38 total tests passing).

## [6.3.0] - 2026-11-23
### Added
- **Direct Browser Print (No PDF Save) Workflow (`main.py`, `engine.py`, `config.json`, `config_manager.py`)**:
  - Added interactive print workflow selector (`_prompt_print_workflow_mode`) in both **Bulk Mode `[1]`** and **Manual Mode `[2]`** to choose between `[1] Save PDF to Disk` (existing `Today_Complaints/` workflow) and `[2] Direct Browser Print (No PDF Save - Straight to Printer)` with validated physical printer confirmation.
  - Added `direct_print=True` execution path in `engine.process_complaint` and `engine.run_batch` that skips Save As dialogs/PDF disk output and sends `Ctrl+P` -> `Enter` straight to the target physical printer, using `direct_print_spool_seconds` (default `3.0` s) in `timings`.
  - If a matching PDF already exists on disk during Direct Browser Print in Bulk Mode, dispatches it directly to the physical printer via `_dispatch_live_print` without re-opening the browser print view.
- **Automatic Windows OS Default Printer Guard (`printer_manager.py`)**:
  - Added `get_default_printer()`, `set_default_printer()`, and the `temporary_default_printer()` context manager so Direct Browser Print temporarily sets the Windows OS default printer to the validated physical printer (and Save PDF mode sets `Microsoft Print to PDF` when installed) and guarantees restoration of the prior OS default printer inside a `try/finally` block on completion, error, or abort (`[ESC]` / `Ctrl+C`).
- **Sliding-Window `win32print` Spool Verification (`printer_manager.py`, `engine.py`)**:
  - Added `wait_for_direct_print_spool()` to capture prior job IDs, detect newly spooled jobs (`job_id not in prior_job_ids`), catch immediate hardware/spooler errors, and safely allow fast-drained jobs.
  - Integrated `enforce_queue_gate`, `reconcile_in_flight_jobs`, and `drain_in_flight_jobs` into Direct Browser Print so active jobs progress cleanly through `SPOOLED` -> `PRINTED` (or `PRINT_FAILED`) in `complaints_state.db`.
- **Automated Test Suite (`test/test_direct_print.py`)**:
  - Added 9 unit and integration tests covering `temporary_default_printer` restoration, `wait_for_direct_print_spool`, direct-print vs saved-PDF reset semantics, `engine.run_batch` / `engine.process_complaint`, and CLI prompts for Bulk `[1]` and Manual `[2]`.

### Changed
- **Updated `[R]` Print Tracker Reset Behavior (`state_manager.py`)**:
  - Updated `reset_printed_tracker_safe()` (triggered by `[R]` in Mode `[5]`) so that after creating a timestamped `.db.bak` snapshot, direct-print rows (`status IN ('SPOOLED', 'PRINTED', 'PRINT_FAILED')` with empty `file_path`) are deleted so they can be re-printed cleanly from ERP, while saved-PDF rows (`file_path != ''`) remain preserved and are downgraded back to `DOWNLOADED`.
  - Added `technician` propagation to `mark_complaint_spooled`, `mark_complaint_printed`, and `mark_complaint_print_failed`.

## [6.2.0] - 2026-11-22
### Added
- **Batch Technician Remarks PDF Stamping (`[7]`, `pdf_remarks.py`)**:
  - Pre-flight validation for `complaint_remarks.xlsx`, recursive PDF matching in `Today_Complaints/`, dynamic vertical border anchoring, auto-scaling Regular Helvetica text (`9.5 pt` down to `6.0 pt` with word-boundary `...` fallback), atomic saves into mirrored `Stamped_Complaints/` folders, and CSV issue reports (`logs/remarks_report_*.csv`).
- **Batch Print Source Switching (`[5]`)**:
  - Added `[S]` source switching between `Today_Complaints/` (Original) and `Stamped_Complaints/` (With Remarks).
- **Automated Test Suite (`test/test_pdf_remarks.py`)**:
  - Added 19 unit and integration tests covering config schema fallback, remarks Excel validation, dynamic border anchoring, font auto-scaling/truncation, and source switching.

## [6.1.2] - 2026-11-16
### Fixed
- Hardened spooler query timeout propagation across dispatch paths and `enforce_queue_gate`, thresholded monochrome fallback `ImageWin.Dib` output, deduplicated active `SpoolerStatusProbe` threads per printer, and kept unobserved in-flight jobs pending on polling query errors.

## [6.1.1] - 2026-11-16
### Fixed
- Fixed PCL XL buffer overflow via 1-bit monochrome GDI `StretchDIBits` streaming (<0.5 MB/page), programmatic `DMCOLOR_MONOCHROME` DEVMODE negotiation, and non-blocking spooler query timeout guard.

## [6.1.0] - 2026-11-14
### Added
- Added in-app self-updater (`updater.py`, `version.py`) with SHA-256 verification and atomic `.bat` swap/rollback, plus automated Disk-to-DB PDF sync (`state_manager.py`).
