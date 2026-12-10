import os
import sys
import json
import copy
import math
import ctypes
import pyautogui

DEFAULT_CONFIG = {
    "screen_metadata": {
        "calibrated_resolution": [1366, 768],
        "calibration_timestamp": "2026-11-08 18:30:00"
    },
    "coordinates": {
        "complaint_input": {"x": 118, "y": 160},
        "main_print_btn": {"x": 1196, "y": 363},
        "ha_field_checkbox": {"x": 764, "y": 419},
        "popup_print_btn": {"x": 671, "y": 493},
        "popup_exit_btn": {"x": 749, "y": 493},
        "otp_add_btn": {"x": 200, "y": 200},
        "otp_complaint_search_btn": {"x": 350, "y": 250},
        "otp_search_input": {"x": 500, "y": 300},
        "otp_reason_search_btn": {"x": 350, "y": 350}
    },
    "timings": {
        "focus_delay": 0.5,
        "record_load_seconds": 3.0,
        "popup_wait_seconds": 2.0,
        "checkbox_wait_seconds": 1.0,
        "browser_pdf_load_seconds": 8.0,
        "foxit_print_dialog_seconds": 2.5,
        "direct_print_spool_seconds": 3.0,
        "save_dialog_seconds": 3.0,
        "file_save_processing_seconds": 4.0,
        "window_switch_seconds": 2.0,
        "popup_close_seconds": 1.0,
        "otp_start_countdown_seconds": 3.0,
        "otp_window_open_seconds": 1.5,
        "otp_search_modal_seconds": 1.5,
        "otp_input_focus_delay_seconds": 0.3,
        "otp_post_paste_delay_seconds": 0.5,
        "otp_query_wait_seconds": 2.5,
        "otp_modal_close_timeout_seconds": 3.0,
        "otp_post_select_delay_seconds": 1.5,
        "otp_reason_focus_seconds": 1.0,
        "otp_enter_delay_seconds": 0.4,
        "otp_between_complaints_seconds": 1.5
    },
    "settings": {
        "excel_path": "complaints.xlsx",
        "complaint_column": "COMPLAINT_NO",
        "technician_column": "TECHNICIAN_NAME",
        "output_dir": "Today_Complaints",
        "progress_file": "completed_complaints.txt",
        "database_file": "complaints_state.db",
        "otp_verify_screen_transitions": True,
        "otp_screen_diff_threshold": 0.03
    },
    "printing": {
        "printer_name": None,
        "max_spool_queue": 3,
        "enable_live_print": False,
        "printed_tracker_file": "printed_complaints.txt",
        "print_dpi": 200,
        "color_mode": "monochrome",
        "monochrome_threshold": 180,
        "spooler_query_timeout": 5.0
    },
    "logging": {
        "log_dir": "logs",
        "log_file": "app.log",
        "max_bytes": 5242880,
        "backup_count": 5,
        "file_level": "DEBUG",
        "console_level": "INFO"
    },
    "updater": {
        "github_repo": "theeabrarrr/bulk_printing",
        "check_on_startup": True,
        "startup_timeout_seconds": 3.0,
        "download_timeout_seconds": 60.0
    },
    "remarks_stamping": {
        "excel_path": "complaint_remarks.xlsx",
        "complaint_column": "COMPLAINT_NO",
        "remarks_column": "REMARKS",
        "input_dir": "Today_Complaints",
        "output_dir": "Stamped_Complaints",
        "rect": {
            "x0": 360.48,
            "y0": 516.70,
            "x1": 603.15,
            "y1": 645.76
        },
        "padding": 4.0,
        "dynamic_anchor": True,
        "anchor_reference_y": 517.08,
        "footer_margin": 32.0,
        "fontname": "helv",
        "max_fontsize": 9.5,
        "min_fontsize": 6.0,
        "fontsize_step": 0.5,
        "lineheight": 1.2
    },
    "otp_batch": {
        "input_path": "",
        "file_patterns": [
            "complaint_pending*.csv",
            "complaint_pending*.xlsx"
        ],
        "complaint_column": "Complaint No",
        "status_column": "Comp Working Status",
        "target_status": "COMPLETED"
    }
}

def set_dpi_awareness():
    """Enforce Per-Monitor DPI awareness on Windows to prevent coordinate distortion."""
    if sys.platform == "win32":
        try:
            # PROCESS_PER_MONITOR_DPI_AWARE = 2
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass

def get_base_dir():
    """
    Returns base directory where the script or frozen .exe is located.
    Ensures portable resolution of files when packaged with PyInstaller.
    """
    if getattr(sys, 'frozen', False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))

def get_config_path(filename="config.json"):
    """Returns absolute path to the configuration file."""
    return os.path.join(get_base_dir(), filename)

def resolve_path(relative_or_absolute_path):
    """Resolves relative file/folder path against the application base directory."""
    if os.path.isabs(relative_or_absolute_path):
        return relative_or_absolute_path
    return os.path.join(get_base_dir(), relative_or_absolute_path)

def get_database_path(config=None):
    """Returns the resolved absolute path to the SQLite state database file."""
    explicit_cfg = config if isinstance(config, dict) else None
    if config is None:
        try:
            config = load_config() or DEFAULT_CONFIG
        except Exception:
            config = DEFAULT_CONFIG
    settings = config.get("settings", DEFAULT_CONFIG["settings"]) if isinstance(config, dict) else DEFAULT_CONFIG["settings"]
    default_db_name = DEFAULT_CONFIG["settings"]["database_file"]

    has_explicit_db = (
        explicit_cfg is not None
        and isinstance(explicit_cfg.get("settings"), dict)
        and bool(str(explicit_cfg["settings"].get("database_file") or "").strip())
    )
    if not has_explicit_db and explicit_cfg is not None:
        # If caller supplied a partial config with a custom legacy tracker path but no database_file,
        # anchor complaints_state.db in that tracker's directory.
        raw_progress = (
            explicit_cfg.get("settings", {}).get("progress_file")
            if isinstance(explicit_cfg.get("settings"), dict)
            else None
        )
        raw_printed = (
            explicit_cfg.get("printing", {}).get("printed_tracker_file")
            if isinstance(explicit_cfg.get("printing"), dict)
            else None
        )
        for legacy_candidate in (raw_printed, raw_progress):
            if legacy_candidate and str(legacy_candidate).strip():
                resolved_legacy = resolve_path(str(legacy_candidate).strip())
                if resolved_legacy.lower().endswith((".db", ".sqlite", ".sqlite3")):
                    return resolved_legacy
                candidate_dir = os.path.dirname(os.path.abspath(resolved_legacy))
                if candidate_dir and os.path.normcase(candidate_dir) != os.path.normcase(os.path.abspath(get_base_dir())):
                    return os.path.join(candidate_dir, default_db_name)

    db_rel = settings.get("database_file", default_db_name)
    if not db_rel or not str(db_rel).strip():
        db_rel = default_db_name
    resolved_db = resolve_path(str(db_rel).strip())
    if resolved_db.lower().endswith(".txt"):
        return os.path.join(os.path.dirname(os.path.abspath(resolved_db)), default_db_name)
    return resolved_db

def load_config(config_path=None):
    """
    Loads and validates config.json.
    Returns None if the configuration file does not exist (triggering first-time setup).
    Raises json.JSONDecodeError if the file exists but has corrupted/invalid JSON syntax,
    preventing silent overwrites of user settings.
    """
    if config_path is None:
        config_path = get_config_path()

    if not os.path.exists(config_path):
        return None

    try:
        with open(config_path, "r", encoding="utf-8") as f:
            cfg = json.load(f)
    except json.JSONDecodeError as e:
        print("\n" + "!" * 65)
        print(" [CRITICAL ERROR] 'config.json' contains invalid JSON syntax!")
        print(f" File path: {config_path}")
        print(f" Error details: {e}")
        print(" To prevent data loss, the bot will NOT overwrite your existing configuration.")
        print(" Please fix the syntax in config.json or delete it to regenerate defaults.")
        print("!" * 65 + "\n")
        raise
    except Exception as e:
        print(f"[!] Unexpected error reading configuration file ({config_path}): {e}")
        raise

    # Deep merge missing sections or keys with defaults
    for section, defaults in DEFAULT_CONFIG.items():
        if section not in cfg or not isinstance(cfg[section], dict):
            cfg[section] = copy.deepcopy(defaults)
        else:
            for k, v in defaults.items():
                if k not in cfg[section]:
                    cfg[section][k] = copy.deepcopy(v)
                elif isinstance(v, dict) and isinstance(cfg[section][k], dict):
                    for sub_k, sub_v in v.items():
                        if sub_k not in cfg[section][k] or cfg[section][k][sub_k] is None:
                            cfg[section][k][sub_k] = copy.deepcopy(sub_v)

    # Deep schema validation: Ensure all UI coordinate targets exist with integer x and y
    validate_coordinates(cfg)

    return cfg

def validate_coordinates(config):
    """
    Validates that all required UI targets exist in config['coordinates']
    and each contains valid integer 'x' and 'y' values.
    Repairs missing/invalid coordinates from DEFAULT_CONFIG and returns (is_valid: bool, config: dict).
    """
    if "coordinates" not in config or not isinstance(config["coordinates"], dict):
        config["coordinates"] = {k: v.copy() for k, v in DEFAULT_CONFIG["coordinates"].items()}
        return False, config

    coords = config["coordinates"]
    default_coords = DEFAULT_CONFIG["coordinates"]
    repaired = False

    for target, default_pt in default_coords.items():
        if target not in coords or not isinstance(coords[target], dict):
            coords[target] = default_pt.copy()
            repaired = True
        else:
            pt = coords[target]
            for axis in ("x", "y"):
                val = pt.get(axis)
                if val is None or not isinstance(val, (int, float)):
                    pt[axis] = default_pt[axis]
                    repaired = True
                else:
                    pt[axis] = int(val)

    return not repaired, config

def save_config(config_data, config_path=None):
    """Saves configuration data dictionary to config.json."""
    if config_path is None:
        config_path = get_config_path()

    with open(config_path, "w", encoding="utf-8") as f:
        json.dump(config_data, f, indent=2)
    return True

def check_resolution_drift(config):
    """
    Checks if current screen resolution differs from calibrated resolution in config.
    Returns (has_drift, current_res, calibrated_res).
    """
    set_dpi_awareness()
    current_size = pyautogui.size()
    current_res = [current_size.width, current_size.height]

    meta = config.get("screen_metadata", {})
    calibrated_res = meta.get("calibrated_resolution", [current_size.width, current_size.height])

    has_drift = (current_res[0] != calibrated_res[0] or current_res[1] != calibrated_res[1])
    return has_drift, current_res, calibrated_res

def get_printing_settings(config=None):
    """
    Returns the printing configuration dictionary, ensuring default fallbacks.
    """
    if config is None:
        config = load_config() or DEFAULT_CONFIG

    printing_cfg = config.get("printing", {})
    default_printing = DEFAULT_CONFIG["printing"]

    merged = {}
    for k, v in default_printing.items():
        merged[k] = printing_cfg.get(k, v)

    # Type safety checks
    try:
        merged["max_spool_queue"] = max(1, int(merged.get("max_spool_queue", 3)))
    except (ValueError, TypeError):
        merged["max_spool_queue"] = 3

    merged["enable_live_print"] = bool(merged.get("enable_live_print", False))

    try:
        merged["print_dpi"] = max(100, min(600, int(merged.get("print_dpi", 200))))
    except (ValueError, TypeError):
        merged["print_dpi"] = 200

    raw_mode = str(merged.get("color_mode") or "monochrome").strip().lower()
    if raw_mode in ("monochrome", "1bit", "1-bit", "bw", "b&w"):
        merged["color_mode"] = "monochrome"
    elif raw_mode in ("grayscale", "greyscale", "gray", "grey", "l"):
        merged["color_mode"] = "grayscale"
    elif raw_mode in ("rgb", "color", "colour"):
        merged["color_mode"] = "rgb"
    else:
        merged["color_mode"] = "monochrome"

    try:
        merged["monochrome_threshold"] = max(1, min(254, int(merged.get("monochrome_threshold", 180))))
    except (ValueError, TypeError):
        merged["monochrome_threshold"] = 180

    try:
        merged["spooler_query_timeout"] = max(0.5, float(merged.get("spooler_query_timeout", 5.0)))
    except (ValueError, TypeError):
        merged["spooler_query_timeout"] = 5.0

    return merged

def get_logging_settings(config=None):
    """
    Returns the logging configuration dictionary, ensuring default fallbacks and type safety.
    """
    if config is None:
        config = load_config() or DEFAULT_CONFIG

    logging_cfg = config.get("logging", {})
    default_logging = DEFAULT_CONFIG["logging"]

    merged = {}
    for k, v in default_logging.items():
        merged[k] = logging_cfg.get(k, v)

    try:
        merged["max_bytes"] = max(1024, int(merged.get("max_bytes", 5242880)))
    except (ValueError, TypeError):
        merged["max_bytes"] = 5242880

    try:
        merged["backup_count"] = max(1, int(merged.get("backup_count", 5)))
    except (ValueError, TypeError):
        merged["backup_count"] = 5

    merged["log_dir"] = str(merged.get("log_dir") or "logs").strip()
    merged["log_file"] = str(merged.get("log_file") or "app.log").strip()
    merged["file_level"] = str(merged.get("file_level") or "DEBUG").strip().upper()
    merged["console_level"] = str(merged.get("console_level") or "INFO").strip().upper()
    return merged

def get_updater_settings(config=None):
    """
    Returns the updater configuration dictionary, ensuring default fallbacks and type safety.
    """
    if config is None:
        config = load_config() or DEFAULT_CONFIG

    updater_cfg = config.get("updater", {}) if isinstance(config, dict) else {}
    if not isinstance(updater_cfg, dict):
        updater_cfg = {}
    default_updater = DEFAULT_CONFIG["updater"]

    merged = {}
    for k, v in default_updater.items():
        merged[k] = updater_cfg.get(k, v)

    repo = str(merged.get("github_repo") or default_updater["github_repo"]).strip()
    merged["github_repo"] = repo if "/" in repo else default_updater["github_repo"]
    merged["check_on_startup"] = bool(merged.get("check_on_startup", True))

    try:
        merged["startup_timeout_seconds"] = max(0.5, float(merged.get("startup_timeout_seconds", 3.0)))
    except (ValueError, TypeError):
        merged["startup_timeout_seconds"] = 3.0

    try:
        merged["download_timeout_seconds"] = max(5.0, float(merged.get("download_timeout_seconds", 60.0)))
    except (ValueError, TypeError):
        merged["download_timeout_seconds"] = 60.0

    return merged


def _parse_finite_float(val, default):
    """Converts val to a finite float, returning default if invalid or boolean."""
    if isinstance(val, bool) or val is None:
        return default
    try:
        parsed = float(val)
    except (ValueError, TypeError):
        return default
    if not math.isfinite(parsed):
        return default
    return parsed


def _parse_nonempty_str(val, default):
    """Returns stripped non-empty string or default."""
    if val is None or isinstance(val, (dict, list, bool)):
        return default
    s = str(val).strip()
    return s if s else default


def get_timings_settings(config=None):
    """
    Returns the timings configuration dictionary with default fallbacks and type-safe bounds.
    """
    if config is None:
        config = load_config() or DEFAULT_CONFIG

    timings_cfg = config.get("timings", {}) if isinstance(config, dict) else {}
    if not isinstance(timings_cfg, dict):
        timings_cfg = {}
    default_timings = DEFAULT_CONFIG["timings"]

    zero_allowed_keys = {
        "otp_start_countdown_seconds",
        "otp_between_complaints_seconds",
    }
    min_bounds = {
        "otp_start_countdown_seconds": 0.0,
        "otp_between_complaints_seconds": 0.0,
        "otp_input_focus_delay_seconds": 0.05,
        "otp_post_paste_delay_seconds": 0.05,
        "otp_enter_delay_seconds": 0.05,
        "focus_delay": 0.05,
        "otp_window_open_seconds": 0.1,
        "otp_search_modal_seconds": 0.1,
        "otp_query_wait_seconds": 0.1,
        "otp_modal_close_timeout_seconds": 0.2,
        "otp_post_select_delay_seconds": 0.1,
        "otp_reason_focus_seconds": 0.1,
    }

    merged = {}
    for k, default_val in default_timings.items():
        raw_val = timings_cfg.get(k, default_val)
        parsed = _parse_finite_float(raw_val, None)
        if parsed is None:
            merged[k] = float(default_val)
            continue
        if k in zero_allowed_keys:
            if parsed < 0.0:
                merged[k] = float(default_val)
            else:
                merged[k] = float(parsed)
        else:
            if parsed <= 0.0:
                merged[k] = float(default_val)
            else:
                floor_val = min_bounds.get(k, 0.05)
                merged[k] = max(floor_val, float(parsed))

    return merged


def get_otp_guard_settings(config=None):
    """
    Returns OTP screen-transition verification settings with safe defaults and bounds.
    """
    if config is None:
        config = load_config() or DEFAULT_CONFIG

    settings_cfg = config.get("settings", {}) if isinstance(config, dict) else {}
    if not isinstance(settings_cfg, dict):
        settings_cfg = {}
    timings_cfg = config.get("timings", {}) if isinstance(config, dict) else {}
    if not isinstance(timings_cfg, dict):
        timings_cfg = {}

    default_settings = DEFAULT_CONFIG["settings"]
    default_verify = default_settings.get("otp_verify_screen_transitions", True)
    default_thresh = default_settings.get("otp_screen_diff_threshold", 0.03)

    if "otp_verify_screen_transitions" in settings_cfg:
        raw_verify = settings_cfg.get("otp_verify_screen_transitions")
    elif "otp_verify_screen_transitions" in timings_cfg:
        raw_verify = timings_cfg.get("otp_verify_screen_transitions")
    else:
        raw_verify = default_verify

    if raw_verify is None:
        verify_bool = bool(default_verify)
    elif isinstance(raw_verify, bool):
        verify_bool = raw_verify
    elif isinstance(raw_verify, str):
        low = raw_verify.strip().lower()
        if low in ("1", "true", "yes", "on"):
            verify_bool = True
        elif low in ("0", "false", "no", "off"):
            verify_bool = False
        else:
            verify_bool = bool(default_verify)
    elif isinstance(raw_verify, (int, float)):
        verify_bool = bool(raw_verify)
    else:
        verify_bool = bool(default_verify)

    if "otp_screen_diff_threshold" in settings_cfg:
        raw_thresh = settings_cfg.get("otp_screen_diff_threshold")
    elif "otp_screen_diff_threshold" in timings_cfg:
        raw_thresh = timings_cfg.get("otp_screen_diff_threshold")
    else:
        raw_thresh = default_thresh

    parsed_thresh = _parse_finite_float(raw_thresh, None)
    if parsed_thresh is None or parsed_thresh <= 0.0 or parsed_thresh > 1.0:
        thresh_val = float(default_thresh)
    else:
        thresh_val = max(0.005, min(0.50, float(parsed_thresh)))

    return {
        "otp_verify_screen_transitions": verify_bool,
        "otp_screen_diff_threshold": thresh_val,
    }


def get_remarks_stamping_settings(config=None):
    """
    Returns the remarks_stamping configuration dictionary with default fallbacks and type safety.
    """
    if config is None:
        config = load_config() or DEFAULT_CONFIG

    remarks_cfg = config.get("remarks_stamping", {}) if isinstance(config, dict) else {}
    if not isinstance(remarks_cfg, dict):
        remarks_cfg = {}
    default_remarks = DEFAULT_CONFIG["remarks_stamping"]

    merged = {}
    for k, v in default_remarks.items():
        if k == "rect":
            continue
        merged[k] = remarks_cfg.get(k, v)

    for str_key in (
        "excel_path",
        "complaint_column",
        "remarks_column",
        "input_dir",
        "output_dir",
        "fontname",
    ):
        merged[str_key] = _parse_nonempty_str(merged.get(str_key), default_remarks[str_key])

    default_rect = default_remarks["rect"]
    raw_rect = remarks_cfg.get("rect")
    if isinstance(raw_rect, dict):
        parsed_rect = {
            axis: _parse_finite_float(raw_rect.get(axis, default_rect[axis]), None)
            for axis in ("x0", "y0", "x1", "y1")
        }
        if (
            all(v is not None for v in parsed_rect.values())
            and parsed_rect["x1"] > parsed_rect["x0"]
            and parsed_rect["y1"] > parsed_rect["y0"]
        ):
            merged["rect"] = parsed_rect
        else:
            merged["rect"] = dict(default_rect)
    else:
        merged["rect"] = dict(default_rect)

    merged["padding"] = max(0.0, _parse_finite_float(merged.get("padding"), default_remarks["padding"]))
    merged["footer_margin"] = max(
        0.0, _parse_finite_float(merged.get("footer_margin"), default_remarks["footer_margin"])
    )

    anchor_y = _parse_finite_float(merged.get("anchor_reference_y"), default_remarks["anchor_reference_y"])
    merged["anchor_reference_y"] = anchor_y if anchor_y > 0.0 else default_remarks["anchor_reference_y"]

    raw_dyn = merged.get("dynamic_anchor", default_remarks["dynamic_anchor"])
    if raw_dyn is None:
        merged["dynamic_anchor"] = default_remarks["dynamic_anchor"]
    elif isinstance(raw_dyn, str):
        merged["dynamic_anchor"] = raw_dyn.strip().lower() in ("1", "true", "yes", "on")
    else:
        merged["dynamic_anchor"] = bool(raw_dyn)

    min_fs = _parse_finite_float(merged.get("min_fontsize"), default_remarks["min_fontsize"])
    merged["min_fontsize"] = max(2.0, min_fs)

    max_fs = _parse_finite_float(merged.get("max_fontsize"), default_remarks["max_fontsize"])
    if max_fs <= 0.0:
        max_fs = default_remarks["max_fontsize"]
    merged["max_fontsize"] = max(merged["min_fontsize"], max_fs)

    step = _parse_finite_float(merged.get("fontsize_step"), default_remarks["fontsize_step"])
    merged["fontsize_step"] = step if step > 0.0 else default_remarks["fontsize_step"]

    lh = _parse_finite_float(merged.get("lineheight"), default_remarks["lineheight"])
    merged["lineheight"] = max(0.8, lh)

    return merged


def get_otp_batch_settings(config=None):
    """
    Returns the otp_batch configuration dictionary with default fallbacks and type safety.
    """
    if config is None:
        config = load_config() or DEFAULT_CONFIG

    otp_cfg = config.get("otp_batch", {}) if isinstance(config, dict) else {}
    if not isinstance(otp_cfg, dict):
        otp_cfg = {}
    default_otp = DEFAULT_CONFIG["otp_batch"]

    raw_in = otp_cfg.get("input_path", default_otp["input_path"])
    if isinstance(raw_in, str):
        input_path = raw_in.strip()
    else:
        input_path = ""

    raw_pats = otp_cfg.get("file_patterns", default_otp["file_patterns"])
    patterns = []
    if isinstance(raw_pats, (list, tuple)):
        for p in raw_pats:
            if p is not None and not isinstance(p, (bool, dict, list)):
                s = str(p).strip()
                if s:
                    patterns.append(s)
    if not patterns:
        patterns = list(default_otp["file_patterns"])

    return {
        "input_path": input_path,
        "file_patterns": patterns,
        "complaint_column": _parse_nonempty_str(
            otp_cfg.get("complaint_column"), default_otp["complaint_column"]
        ),
        "status_column": _parse_nonempty_str(
            otp_cfg.get("status_column"), default_otp["status_column"]
        ),
        "target_status": _parse_nonempty_str(
            otp_cfg.get("target_status"), default_otp["target_status"]
        ),
    }

def get_configured_printer(config=None):
    """
    Resolves the target printer name.
    1. Returns config["printing"]["printer_name"] if specified and installed.
    2. If unconfigured or disconnected, prioritizes physical/hardware printers first.
    3. Falls back to the Windows system default printer if no physical printer is found.
    Returns:
        (printer_name: str or None, is_fallback: bool)
    """
    import printer_manager as pm

    settings = get_printing_settings(config)
    configured = settings.get("printer_name")
    installed = pm.get_installed_printers()

    if configured and configured in installed:
        return configured, False

    # Prefer physical hardware printers over virtual software printers
    physical_printers = [p for p in installed if pm.classify_printer(p) == "PHYSICAL"]
    if physical_printers:
        return physical_printers[0], True

    # Fallback to system default
    default_p = pm.get_default_printer()
    if default_p:
        return default_p, True

    if installed:
        return installed[0], True

    return None, False

if __name__ == "__main__":
    set_dpi_awareness()
    print("Testing config_manager...")
    base_dir = get_base_dir()
    print(f"Base Directory: {base_dir}")
    cfg = load_config()
    if cfg:
        print("Config successfully loaded.")
        drift, curr, calib = check_resolution_drift(cfg)
        print(f"Resolution check: Current={curr}, Calibrated={calib}, Drift Detected={drift}")
    else:
        print("Config file not found or failed to load.")
