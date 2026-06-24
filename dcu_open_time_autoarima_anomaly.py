from __future__ import annotations

import argparse
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from statistics import NormalDist

import numpy as np
import pandas as pd


DEFAULT_DATA_DIR = Path.home() / "Documents" / "\ubb38 \uc2dc\uac04 \ub370\uc774\ud130 csv"
DEFAULT_CSV = DEFAULT_DATA_DIR / "dcu_open_time_stats_daily_202606231057.csv"
PYTHON312_EXE = Path.home() / "AppData" / "Local" / "Programs" / "Python" / "Python312" / "python.exe"

# =========================
# USER_INPUT: edit here and run this file.
# =========================
# DETECT_DATE can be None. If None, the latest date for the selected door is used.
RUN_CONFIG = {
    "fleet_id": 10,
    "car_no": 4,
    "door_no": 4,
    "detect_date": "2026-06-15",
    "csv_path": DEFAULT_CSV,
    "side_rule": "halves",  # "halves": 1-3 vs 4-6, "odd-even": odd vs even
    "alpha": 0.01,  # 0.01 means a 99% prediction interval.
    "score_scale": 25.0,
    "show_plot": False,
    "save_dir": None,  # example: DEFAULT_DATA_DIR / "autoarima_results"
}

# Minimum practically meaningful delay, in seconds, by hierarchy level.
#
# These are temporary operating thresholds because no confirmed field threshold
# was provided yet. Keep them here, in one place, so the detection policy can be
# tuned later without hunting through the scoring logic.
#
# Important: an ARIMA 99% upper prediction interval crossing alone is not a
# final equipment anomaly. A level is final ANOMALY only when both are true:
#   1. actual > upper_ci
#   2. actual - forecast >= MIN_EFFECT_SECONDS[score_name]
MIN_EFFECT_SECONDS = {
    "S_door": 0.05,
    "S_fleet_side": 0.03,
    "S_fleet": 0.03,
    "S_global_side": 0.02,
    "S_global": 0.02,
}

# Absolute engineering guardrail settings.
#
# Slow direction:
#   Keep the existing ARIMA upper prediction interval check, but require the
#   absolute upper limit too before calling it a slow inspection anomaly.
#
# Fast direction:
#   Do not use ARIMA. A value below ABSOLUTE_LOWER_LIMIT is treated as a separate
#   fast-opening anomaly because it is an engineering boundary, not an ARIMA
#   upper-tail event.
ABSOLUTE_UPPER_LIMIT = 6.65
ABSOLUTE_LOWER_LIMIT = 6.35

# EWMA trend detection settings.
#
# EWMA is intentionally separate from the point anomaly score. It does not
# replace the ARIMA one-day point check; it detects whether positive forecast
# residuals have been persistently elevated over several observations.
#
# These defaults are initial operating values. Tune them later with backtests.
EWMA_ALPHA = 0.2
EWMA_Z_CAP = 4.0
EWMA_WATCH_QUANTILE = 0.95
EWMA_ANOMALY_QUANTILE = 0.99
EWMA_PERSIST_WINDOW = 3
EWMA_PERSIST_COUNT = 2

# Walk-forward EWMA needs enough prior history to fit a reasonable ARIMA model
# and enough valid EWMA observations to estimate empirical quantile limits.
EWMA_MIN_PRIOR_OBS = 30
EWMA_MIN_VALID_EWMA = 20

LEVEL_LABELS = {
    "door": "S_door",
    "fleet_side": "S_fleet_side",
    "fleet": "S_fleet",
    "global_side": "S_global_side",
    "global": "S_global",
}

STATUS_PRIORITY = {
    "NORMAL": 0,
    "STATISTICAL_SHIFT": 1,
    "UPPER_BASELINE_WATCH": 2,
    "SLOW_ANOMALY": 3,
    "FAST_ANOMALY": 3,
}


@dataclass(frozen=True)
class SeriesSpec:
    level: str
    score_name: str
    description: str
    data: pd.DataFrame


def require_auto_arima():
    try:
        from pmdarima import auto_arima
    except ImportError as exc:
        current_python = Path(sys.executable)
        if (
            PYTHON312_EXE.exists()
            and current_python.resolve() != PYTHON312_EXE.resolve()
            and "--no-python-redirect" not in sys.argv
        ):
            print("pmdarima is not installed in this Python:")
            print(f"  {current_python}")
            print("Re-running with Python312 where pmdarima is installed:")
            print(f"  {PYTHON312_EXE}")
            cmd = [str(PYTHON312_EXE), str(Path(__file__).resolve()), *sys.argv[1:], "--no-python-redirect"]
            completed = subprocess.run(cmd)
            raise SystemExit(completed.returncode) from exc
        raise SystemExit(
            "pmdarima is required.\n"
            f"Current Python executable:\n  {sys.executable}\n"
            "If you already installed pmdarima, run this file with the same Python.\n"
            "In this PC, packages appear to be installed under Python312, so try:\n"
            f"  {PYTHON312_EXE} {Path(__file__).resolve()}\n"
            "Install once:\n"
            "  pip install pandas numpy matplotlib pmdarima sqlalchemy psycopg2-binary\n"
        ) from exc
    return auto_arima


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Score one dcu_open_time door/day with five AutoARIMA hierarchy models."
    )
    parser.add_argument("--source", choices=["csv", "postgres"], default="csv")
    parser.add_argument("--csv", type=Path, default=RUN_CONFIG["csv_path"])
    parser.add_argument("--pg-url", default=None, help="SQLAlchemy PostgreSQL URL.")
    parser.add_argument("--table", default="dcu_open_time_stats_daily")
    parser.add_argument("--fleet-id", type=int, default=RUN_CONFIG["fleet_id"])
    parser.add_argument("--car-no", type=int, default=RUN_CONFIG["car_no"])
    parser.add_argument("--door-no", type=int, default=RUN_CONFIG["door_no"])
    parser.add_argument(
        "--date",
        default=RUN_CONFIG["detect_date"],
        help="Detection date, e.g. 2026-06-15. Default: latest date for selected door.",
    )
    parser.add_argument(
        "--side-rule",
        choices=["halves", "odd-even"],
        default=RUN_CONFIG["side_rule"],
        help="halves: doors 1-3 vs 4-6. odd-even: odd doors vs even doors.",
    )
    parser.add_argument(
        "--aggregate",
        choices=["weighted", "simple"],
        default="weighted",
        help="weighted uses sample_count-weighted mean when sample_count exists.",
    )
    parser.add_argument(
        "--alpha",
        type=float,
        default=RUN_CONFIG["alpha"],
        help="Prediction interval alpha. 0.01 means a 99%% prediction interval.",
    )
    parser.add_argument(
        "--score-scale",
        type=float,
        default=RUN_CONFIG["score_scale"],
        help="Score = min(100, score_scale * upper_z).",
    )
    parser.add_argument("--max-p", type=int, default=5)
    parser.add_argument("--max-q", type=int, default=5)
    parser.add_argument("--max-d", type=int, default=2)
    parser.add_argument("--seasonal", action="store_true")
    parser.add_argument("--m", type=int, default=7)
    parser.add_argument(
        "--plot",
        action="store_true",
        default=RUN_CONFIG["show_plot"],
        help="Show diagnostic plots.",
    )
    parser.add_argument(
        "--save-dir",
        type=Path,
        default=RUN_CONFIG["save_dir"],
        help="Optional. Save score CSV and plots only when this is provided.",
    )
    parser.add_argument(
        "--no-python-redirect",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    return parser.parse_args()


def load_data(args: argparse.Namespace) -> pd.DataFrame:
    if args.source == "csv":
        if not args.csv.exists():
            raise FileNotFoundError(f"CSV not found: {args.csv}")
        df = pd.read_csv(args.csv)
    else:
        if not args.pg_url:
            raise SystemExit("--pg-url is required when --source postgres is used.")
        try:
            from sqlalchemy import create_engine
        except ImportError as exc:
            raise SystemExit("Install sqlalchemy and psycopg2-binary for PostgreSQL.") from exc
        query = (
            "select oper_datetime, fleet_id, car_no, door_no, mean, variance, "
            f"sample_count from {args.table}"
        )
        df = pd.read_sql(query, create_engine(args.pg_url))

    required = {"oper_datetime", "fleet_id", "car_no", "door_no", "mean"}
    missing = required - set(df.columns)
    if missing:
        raise SystemExit(f"Missing required columns: {sorted(missing)}")

    df = df.copy()
    df["oper_datetime"] = pd.to_datetime(df["oper_datetime"], errors="coerce", utc=True)
    df = df.dropna(subset=["oper_datetime", "fleet_id", "car_no", "door_no", "mean"])
    df["oper_date"] = df["oper_datetime"].dt.tz_convert("Asia/Seoul").dt.date
    for col in ["fleet_id", "car_no", "door_no"]:
        df[col] = df[col].astype(int)
    df["mean"] = pd.to_numeric(df["mean"], errors="coerce")
    df = df.dropna(subset=["mean"])
    if "sample_count" in df.columns:
        df["sample_count"] = pd.to_numeric(df["sample_count"], errors="coerce").fillna(0.0)
    return df.sort_values("oper_date")


def selected_side_doors(df: pd.DataFrame, door_no: int, side_rule: str) -> tuple[str, set[int]]:
    doors = sorted(int(v) for v in df["door_no"].dropna().unique())
    if door_no not in doors:
        raise SystemExit(f"door_no={door_no} is not present. Available: {doors}")
    if side_rule == "odd-even":
        parity = door_no % 2
        return ("odd" if parity else "even"), {v for v in doors if v % 2 == parity}

    midpoint = len(doors) // 2
    left = set(doors[:midpoint])
    right = set(doors[midpoint:])
    return (f"{min(left)}-{max(left)}", left) if door_no in left else (f"{min(right)}-{max(right)}", right)


def aggregate_daily(df: pd.DataFrame, method: str) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame(columns=["oper_date", "y", "row_count", "sample_count"])
    if method == "weighted" and "sample_count" in df.columns and df["sample_count"].sum() > 0:
        work = df.assign(weighted_mean=df["mean"] * df["sample_count"])
        out = (
            work.groupby("oper_date", as_index=False)
            .agg(
                weighted_sum=("weighted_mean", "sum"),
                sample_count=("sample_count", "sum"),
                row_count=("mean", "size"),
            )
            .query("sample_count > 0")
        )
        out["y"] = out["weighted_sum"] / out["sample_count"]
        return out[["oper_date", "y", "row_count", "sample_count"]].sort_values("oper_date")

    out = df.groupby("oper_date", as_index=False).agg(y=("mean", "mean"), row_count=("mean", "size"))
    out["sample_count"] = np.nan
    return out[["oper_date", "y", "row_count", "sample_count"]].sort_values("oper_date")


def build_hierarchy(
    df: pd.DataFrame,
    fleet_id: int,
    car_no: int,
    door_no: int,
    side_rule: str = "halves",
    aggregate: str = "weighted",
) -> list[SeriesSpec]:
    selected = df[(df["fleet_id"] == fleet_id) & (df["car_no"] == car_no) & (df["door_no"] == door_no)]
    if selected.empty:
        raise SystemExit(f"No data for fleet={fleet_id}, car={car_no}, door={door_no}.")

    side_label, side_doors = selected_side_doors(df, door_no, side_rule)
    same_fleet = df["fleet_id"] == fleet_id
    same_side = df["door_no"].isin(side_doors)
    car_count = df["car_no"].nunique()

    raw_specs = [
        ("door", f"fleet {fleet_id}, car {car_no}, door {door_no}", selected),
        ("fleet_side", f"fleet {fleet_id}, side {side_label} ({len(side_doors) * car_count} doors)", df[same_fleet & same_side]),
        ("fleet", f"fleet {fleet_id}, all 48 doors", df[same_fleet]),
        ("global_side", f"all fleets, side {side_label}", df[same_side]),
        ("global", "all fleets, all doors", df),
    ]
    return [
        SeriesSpec(level, LEVEL_LABELS[level], desc, aggregate_daily(frame, aggregate))
        for level, desc, frame in raw_specs
    ]


def latest_selected_date(df: pd.DataFrame, fleet_id: int, car_no: int, door_no: int):
    selected = df[(df["fleet_id"] == fleet_id) & (df["car_no"] == car_no) & (df["door_no"] == door_no)]
    if selected.empty:
        raise SystemExit(f"No data for fleet={fleet_id}, car={car_no}, door={door_no}.")
    return selected["oper_date"].max()


def one_step_arima_forecast(history: np.ndarray, args: argparse.Namespace, auto_arima) -> dict:
    """Fit AutoARIMA on prior observations only and forecast the next value.

    This helper is used by both the existing point anomaly check and the new
    EWMA walk-forward residual calculation. Keeping it centralized prevents the
    point and trend paths from drifting apart.
    """
    if len(history) < 3:
        raise ValueError(f"AutoARIMA needs at least 3 observations, got {len(history)}")

    model = auto_arima(
        np.asarray(history, dtype=float),
        start_p=0,
        start_q=0,
        max_p=args.max_p,
        max_q=args.max_q,
        max_d=args.max_d,
        seasonal=args.seasonal,
        m=args.m if args.seasonal else 1,
        stepwise=True,
        suppress_warnings=True,
        error_action="ignore",
        trace=False,
    )
    pred, confint = model.predict(n_periods=1, return_conf_int=True, alpha=args.alpha)
    forecast = float(pred[0])
    lower_ci = float(confint[0, 0])
    upper_ci = float(confint[0, 1])
    zcrit = NormalDist().inv_cdf(1.0 - args.alpha / 2.0)
    se = (upper_ci - forecast) / zcrit
    if not np.isfinite(se) or se <= 0:
        raise ValueError(f"Invalid prediction standard error: {se}")

    return {
        "forecast": forecast,
        "lower_ci": lower_ci,
        "upper_ci": upper_ci,
        "se": float(se),
        "model_order": str(model.order),
        "seasonal_order": str(getattr(model, "seasonal_order", None)),
    }


def point_status_from_forecast(
    spec: SeriesSpec,
    actual_value: float,
    forecast: float,
    se: float,
    upper_ci: float,
    args: argparse.Namespace,
) -> dict:
    """Calculate the point anomaly status without mixing in EWMA trend state."""
    forecast_delta_seconds = actual_value - forecast
    excess_over_ci_seconds = max(0.0, actual_value - upper_ci)
    arima_upper_exceed = actual_value > upper_ci
    absolute_upper_exceed = actual_value > ABSOLUTE_UPPER_LIMIT
    absolute_lower_exceed = actual_value < ABSOLUTE_LOWER_LIMIT
    absolute_upper_excess_seconds = max(0.0, actual_value - ABSOLUTE_UPPER_LIMIT)
    absolute_lower_excess_seconds = max(0.0, ABSOLUTE_LOWER_LIMIT - actual_value)
    upper_z = max(0.0, forecast_delta_seconds / se)

    # statistical_score is a rarity/intensity indicator, not a probability.
    # A score such as 96 does NOT mean "96% anomaly probability"; it only means
    # the upper-side standardized forecast error is large under this temporary
    # 25-points-per-z scaling.
    statistical_score = min(100.0, args.score_scale * upper_z)
    slow_score = statistical_score
    # Fast anomalies are not scored with ARIMA upper-tail z. The lower limit is
    # an absolute hard guardrail, so once actual < 6.35 the fast-side score is
    # explicitly raised to 100. This makes lower-limit anomalies visible in the
    # score columns instead of hiding them behind upper_z/statistical_score.
    fast_score = 100.0 if absolute_lower_exceed else 0.0

    status = determine_point_status(
        arima_upper_exceed=arima_upper_exceed,
        absolute_upper_exceed=absolute_upper_exceed,
        absolute_lower_exceed=absolute_lower_exceed,
    )

    # Only slow anomalies use the ARIMA-derived statistical score. Fast anomalies
    # are absolute engineering alarms, so they get a full operational score
    # without pretending that upper-tail ARIMA rarity applies to the fast side.
    if status == "SLOW_ANOMALY":
        operational_score = slow_score
    elif status == "FAST_ANOMALY":
        operational_score = fast_score
    else:
        operational_score = 0.0

    return {
        "upper_z": upper_z,
        "forecast_delta_seconds": forecast_delta_seconds,
        "excess_over_ci_seconds": excess_over_ci_seconds,
        "absolute_upper_limit": ABSOLUTE_UPPER_LIMIT,
        "absolute_lower_limit": ABSOLUTE_LOWER_LIMIT,
        "absolute_upper_excess_seconds": absolute_upper_excess_seconds,
        "absolute_lower_excess_seconds": absolute_lower_excess_seconds,
        "arima_upper_exceed": arima_upper_exceed,
        "absolute_upper_exceed": absolute_upper_exceed,
        "absolute_lower_exceed": absolute_lower_exceed,
        # Backward-readable aliases retained for existing CSV consumers.
        "statistical_exceed": arima_upper_exceed,
        "baseline_exceed": absolute_upper_exceed,
        # Backward-readable aliases retained for existing CSV consumers.
        "delta_seconds": forecast_delta_seconds,
        "excess_over_ci": excess_over_ci_seconds,
        "min_effect_seconds": MIN_EFFECT_SECONDS[spec.score_name],
        "statistical_score": statistical_score,
        "slow_score": slow_score,
        "fast_score": fast_score,
        "point_operational_score": operational_score,
        "operational_score": operational_score,
        "statistical_anomaly": arima_upper_exceed,
        "practical_anomaly": absolute_upper_exceed or absolute_lower_exceed,
        "inspection_required": status in {"SLOW_ANOMALY", "FAST_ANOMALY"},
        "point_status": status,
        # Backward-readable alias in saved outputs.
        "status": status,
    }


def determine_point_status(
    arima_upper_exceed: bool,
    absolute_upper_exceed: bool,
    absolute_lower_exceed: bool,
) -> str:
    """Classify one-day point status with separate slow and fast rules."""
    if absolute_lower_exceed:
        return "FAST_ANOMALY"
    if arima_upper_exceed and absolute_upper_exceed:
        return "SLOW_ANOMALY"
    if absolute_upper_exceed:
        return "UPPER_BASELINE_WATCH"
    if arima_upper_exceed:
        return "STATISTICAL_SHIFT"
    return "NORMAL"


def validate_guardrail_examples() -> None:
    """Validate absolute upper/lower point-status guardrail examples."""
    examples = [
        {
            "actual": 6.51,
            "upper_ci": 6.49,
            "expected": "STATISTICAL_SHIFT",
        },
        {
            "actual": 6.66,
            "upper_ci": 6.70,
            "expected": "UPPER_BASELINE_WATCH",
        },
        {
            "actual": 6.65,
            "upper_ci": 6.57,
            "expected": "STATISTICAL_SHIFT",
        },
        {
            "actual": 6.66,
            "upper_ci": 6.57,
            "expected": "SLOW_ANOMALY",
        },
        {
            "actual": 6.34,
            "upper_ci": 6.20,
            "expected": "FAST_ANOMALY",
        },
    ]
    for idx, case in enumerate(examples, start=1):
        status = determine_point_status(
            arima_upper_exceed=case["actual"] > case["upper_ci"],
            absolute_upper_exceed=case["actual"] > ABSOLUTE_UPPER_LIMIT,
            absolute_lower_exceed=case["actual"] < ABSOLUTE_LOWER_LIMIT,
        )
        assert status == case["expected"], (
            f"Guardrail example {idx} failed: expected {case['expected']}, got {status}"
        )

    assert determine_point_status(
        arima_upper_exceed=False,
        absolute_upper_exceed=False,
        absolute_lower_exceed=True,
    ) == "FAST_ANOMALY"


def fit_one_step_forecast(spec: SeriesSpec, detect_date, args: argparse.Namespace, auto_arima) -> dict:
    ts = spec.data.dropna(subset=["y"]).sort_values("oper_date").reset_index(drop=True)
    train = ts[ts["oper_date"] < detect_date].copy()
    actual = ts[ts["oper_date"] == detect_date].copy()
    if actual.empty:
        raise ValueError(f"{spec.score_name}: no actual value on {detect_date}")
    if len(train) < 12:
        raise ValueError(f"{spec.score_name}: at least 12 prior days are required, got {len(train)}")

    y = float(actual["y"].iloc[0])
    forecast_info = one_step_arima_forecast(train["y"].to_numpy(dtype=float), args, auto_arima)
    point_info = point_status_from_forecast(
        spec=spec,
        actual_value=y,
        forecast=forecast_info["forecast"],
        se=forecast_info["se"],
        upper_ci=forecast_info["upper_ci"],
        args=args,
    )

    return {
        "level": spec.level,
        "score_name": spec.score_name,
        "description": spec.description,
        "detect_date": detect_date,
        "train_days": len(train),
        "actual": y,
        "forecast": forecast_info["forecast"],
        "alpha": args.alpha,
        "prediction_interval": f"{(1.0 - args.alpha) * 100:.2f}%",
        "se": forecast_info["se"],
        "lower_ci": forecast_info["lower_ci"],
        "upper_ci": forecast_info["upper_ci"],
        **point_info,
        "model_order": forecast_info["model_order"],
        "seasonal_order": forecast_info["seasonal_order"],
    }


def ewma_step(previous_ewma: float, residual_z: float) -> tuple[float, float]:
    """Apply EWMA to a capped copy of residual_z while preserving raw residual_z."""
    ewma_input_z = float(np.clip(residual_z, -EWMA_Z_CAP, EWMA_Z_CAP))
    ewma_z = EWMA_ALPHA * ewma_input_z + (1.0 - EWMA_ALPHA) * previous_ewma
    return ewma_input_z, float(ewma_z)


def ewma_status_rank(status: str) -> int:
    # Higher is more severe. INSUFFICIENT_DATA is preserved as its own state and
    # should not be treated as normal when aggregating reporting fields.
    return {
        "INSUFFICIENT_DATA": -1,
        "NORMAL": 0,
        "TREND_WATCH": 1,
        "TREND_ANOMALY": 2,
    }.get(status, -1)


def combine_ewma_statuses(*statuses: str) -> str:
    valid = [s for s in statuses if s != "INSUFFICIENT_DATA"]
    if valid:
        return max(valid, key=ewma_status_rank)
    return "INSUFFICIENT_DATA"


def insufficient_ewma_result(reason: str, point_row: dict | None = None, valid_count: int = 0) -> dict:
    residual = np.nan
    residual_z = np.nan
    if point_row is not None:
        residual = point_row["actual"] - point_row["forecast"]
        if np.isfinite(point_row.get("se", np.nan)) and point_row["se"] > 0:
            residual_z = residual / point_row["se"]
    return {
        "residual": residual,
        "residual_z": residual_z,
        "ewma_input_z": np.nan,
        "ewma_z": np.nan,
        "ewma_watch_limit": np.nan,
        "ewma_anomaly_limit": np.nan,
        "recent_watch_exceed_count": 0,
        "trend_status": "INSUFFICIENT_DATA",
        "ewma_status": "INSUFFICIENT_DATA",
        "ewma_reason": reason,
        "ewma_training_valid_count": int(valid_count),
    }


def compute_ewma_trend(
    spec: SeriesSpec,
    detect_date,
    point_row: dict,
    args: argparse.Namespace,
    auto_arima,
) -> dict:
    """Compute a separate EWMA trend status for one hierarchy series.

    The EWMA limits are estimated only from walk-forward residuals before the
    detection date. For each historical day, the ARIMA model is fit using only
    data before that day, then the one-step residual_z is fed into EWMA. This
    avoids future leakage and mirrors the daily automatic execution workflow.
    """
    ts = spec.data.dropna(subset=["y"]).sort_values("oper_date").reset_index(drop=True)
    detect_matches = ts.index[ts["oper_date"] == detect_date].tolist()
    if not detect_matches:
        return insufficient_ewma_result(f"no actual value on {detect_date}", point_row)

    detect_idx = detect_matches[0]
    if detect_idx < EWMA_MIN_PRIOR_OBS:
        return insufficient_ewma_result(
            f"needs at least {EWMA_MIN_PRIOR_OBS} prior observations", point_row
        )

    previous_ewma = 0.0
    training_rows = []

    # Build the training EWMA distribution from dates strictly before t.
    #
    # A full auto_arima search at every historical date is too slow for daily
    # operation. Instead, choose the ARIMA order from the first prior window,
    # then walk forward as predict -> score residual -> update(actual). This
    # still avoids future leakage: every historical residual is forecast from a
    # model that has only seen observations before that day.
    try:
        walk_model = auto_arima(
            ts.loc[: EWMA_MIN_PRIOR_OBS - 1, "y"].to_numpy(dtype=float),
            start_p=0,
            start_q=0,
            max_p=args.max_p,
            max_q=args.max_q,
            max_d=args.max_d,
            seasonal=args.seasonal,
            m=args.m if args.seasonal else 1,
            stepwise=True,
            suppress_warnings=True,
            error_action="ignore",
            trace=False,
        )
    except Exception as exc:
        return insufficient_ewma_result(f"initial EWMA AutoARIMA fit failed: {exc}", point_row)

    zcrit = NormalDist().inv_cdf(1.0 - args.alpha / 2.0)
    for idx in range(EWMA_MIN_PRIOR_OBS, detect_idx):
        actual_value = float(ts.loc[idx, "y"])
        try:
            pred, confint = walk_model.predict(n_periods=1, return_conf_int=True, alpha=args.alpha)
            forecast = float(pred[0])
            upper_ci = float(confint[0, 1])
            se = (upper_ci - forecast) / zcrit
            if not np.isfinite(se) or se <= 0:
                raise ValueError(f"invalid walk-forward se: {se}")
        except Exception as exc:
            training_rows.append(
                {
                    "oper_date": ts.loc[idx, "oper_date"],
                    "residual": np.nan,
                    "residual_z": np.nan,
                    "ewma_input_z": np.nan,
                    "ewma_z": np.nan,
                    "error": str(exc),
                }
            )
            # Even if prediction metadata fails, try to update with the observed
            # value so the walk-forward state remains aligned with time.
            try:
                walk_model.update([actual_value], maxiter=5)
            except Exception:
                pass
            continue

        residual = actual_value - forecast
        residual_z = residual / se
        if not np.isfinite(residual_z):
            training_rows.append(
                {
                    "oper_date": ts.loc[idx, "oper_date"],
                    "residual": residual,
                    "residual_z": np.nan,
                    "ewma_input_z": np.nan,
                    "ewma_z": np.nan,
                    "error": "invalid residual_z",
                }
            )
            continue

        ewma_input_z, previous_ewma = ewma_step(previous_ewma, residual_z)
        training_rows.append(
            {
                "oper_date": ts.loc[idx, "oper_date"],
                "residual": residual,
                "residual_z": residual_z,
                "ewma_input_z": ewma_input_z,
                "ewma_z": previous_ewma,
                "error": "",
            }
        )
        try:
            walk_model.update([actual_value], maxiter=5)
        except Exception as exc:
            training_rows[-1]["error"] = f"model update failed: {exc}"
            break

    training_ewma = pd.Series([r["ewma_z"] for r in training_rows], dtype="float64").dropna()
    if len(training_ewma) < EWMA_MIN_VALID_EWMA:
        return insufficient_ewma_result(
            (
                f"needs at least {EWMA_MIN_VALID_EWMA} valid training EWMA values, "
                f"got {len(training_ewma)}"
            ),
            point_row,
            len(training_ewma),
        )

    ewma_watch_limit = float(training_ewma.quantile(EWMA_WATCH_QUANTILE))
    ewma_anomaly_limit = float(training_ewma.quantile(EWMA_ANOMALY_QUANTILE))

    residual = point_row["actual"] - point_row["forecast"]
    residual_z = residual / point_row["se"]
    if not np.isfinite(residual_z):
        return insufficient_ewma_result("current residual_z is invalid", point_row, len(training_ewma))

    ewma_input_z, current_ewma = ewma_step(float(training_ewma.iloc[-1]), residual_z)
    recent_ewma = list(training_ewma.tail(max(0, EWMA_PERSIST_WINDOW - 1))) + [current_ewma]
    recent_ewma = recent_ewma[-EWMA_PERSIST_WINDOW:]
    recent_watch_exceed_count = int(sum(v >= ewma_watch_limit for v in recent_ewma))

    if current_ewma >= ewma_anomaly_limit:
        trend_status = "TREND_ANOMALY"
    elif recent_watch_exceed_count >= EWMA_PERSIST_COUNT:
        trend_status = "TREND_WATCH"
    else:
        trend_status = "NORMAL"

    return {
        "residual": residual,
        "residual_z": residual_z,
        "ewma_input_z": ewma_input_z,
        "ewma_z": current_ewma,
        "ewma_watch_limit": ewma_watch_limit,
        "ewma_anomaly_limit": ewma_anomaly_limit,
        "recent_watch_exceed_count": recent_watch_exceed_count,
        "trend_status": trend_status,
        "ewma_status": trend_status,
        "ewma_reason": "",
        "ewma_training_valid_count": int(len(training_ewma)),
    }


def build_ewma_plot_frame(
    spec: SeriesSpec,
    detect_date,
    point_row: dict,
    args: argparse.Namespace,
    auto_arima,
) -> pd.DataFrame:
    """Build EWMA diagnostic history for plotting only.

    This repeats the same leak-free predict -> residual -> update loop used by
    compute_ewma_trend, but keeps every historical point so the plot can show
    residual_z, ewma_z, and the learned watch/anomaly limits together.
    """
    ts = spec.data.dropna(subset=["y"]).sort_values("oper_date").reset_index(drop=True)
    detect_matches = ts.index[ts["oper_date"] == detect_date].tolist()
    if not detect_matches or detect_matches[0] < EWMA_MIN_PRIOR_OBS:
        return pd.DataFrame()

    detect_idx = detect_matches[0]
    try:
        walk_model = auto_arima(
            ts.loc[: EWMA_MIN_PRIOR_OBS - 1, "y"].to_numpy(dtype=float),
            start_p=0,
            start_q=0,
            max_p=args.max_p,
            max_q=args.max_q,
            max_d=args.max_d,
            seasonal=args.seasonal,
            m=args.m if args.seasonal else 1,
            stepwise=True,
            suppress_warnings=True,
            error_action="ignore",
            trace=False,
        )
    except Exception:
        return pd.DataFrame()

    zcrit = NormalDist().inv_cdf(1.0 - args.alpha / 2.0)
    previous_ewma = 0.0
    rows = []
    for idx in range(EWMA_MIN_PRIOR_OBS, detect_idx):
        actual_value = float(ts.loc[idx, "y"])
        try:
            pred, confint = walk_model.predict(n_periods=1, return_conf_int=True, alpha=args.alpha)
            forecast = float(pred[0])
            upper_ci = float(confint[0, 1])
            se = (upper_ci - forecast) / zcrit
            if not np.isfinite(se) or se <= 0:
                raise ValueError("invalid se")
            residual = actual_value - forecast
            residual_z = residual / se
            ewma_input_z, previous_ewma = ewma_step(previous_ewma, residual_z)
            rows.append(
                {
                    "oper_date": ts.loc[idx, "oper_date"],
                    "residual_z": residual_z,
                    "ewma_input_z": ewma_input_z,
                    "ewma_z": previous_ewma,
                    "phase": "training",
                }
            )
        except Exception:
            rows.append(
                {
                    "oper_date": ts.loc[idx, "oper_date"],
                    "residual_z": np.nan,
                    "ewma_input_z": np.nan,
                    "ewma_z": np.nan,
                    "phase": "training",
                }
            )
        try:
            walk_model.update([actual_value], maxiter=5)
        except Exception:
            break

    prior_ewma = pd.Series([r["ewma_z"] for r in rows], dtype="float64").dropna()
    previous_ewma = float(prior_ewma.iloc[-1]) if not prior_ewma.empty else 0.0
    ewma_input_z, current_ewma = ewma_step(previous_ewma, point_row["residual_z"])
    rows.append(
        {
            "oper_date": detect_date,
            "residual_z": point_row["residual_z"],
            "ewma_input_z": ewma_input_z,
            "ewma_z": current_ewma,
            "phase": "target",
        }
    )
    return pd.DataFrame(rows)


def score_door_day(df: pd.DataFrame, args: argparse.Namespace) -> tuple[pd.DataFrame, dict, list[SeriesSpec]]:
    auto_arima = require_auto_arima()
    detect_date = (
        pd.to_datetime(args.date).date()
        if args.date
        else latest_selected_date(df, args.fleet_id, args.car_no, args.door_no)
    )
    specs = build_hierarchy(
        df=df,
        fleet_id=args.fleet_id,
        car_no=args.car_no,
        door_no=args.door_no,
        side_rule=args.side_rule,
        aggregate=args.aggregate,
    )
    rows = []
    for spec in specs:
        print(f"AutoARIMA: {spec.score_name} / {spec.description} / train < {detect_date}")
        point_row = fit_one_step_forecast(spec, detect_date, args, auto_arima)
        print(f"EWMA: {spec.score_name} walk-forward trend residuals")
        trend_row = compute_ewma_trend(spec, detect_date, point_row, args, auto_arima)
        rows.append({**point_row, **trend_row})

    result = pd.DataFrame(rows)
    operational_scores = dict(zip(result["score_name"], result["operational_score"]))
    statuses = dict(zip(result["score_name"], result["point_status"]))
    trend_statuses = dict(zip(result["score_name"], result["trend_status"]))
    s_local = max(operational_scores["S_fleet_side"], operational_scores["S_fleet"])
    s_system = max(operational_scores["S_global_side"], operational_scores["S_global"])
    s_final = 0.60 * operational_scores["S_door"] + 0.25 * s_local + 0.15 * s_system
    door_status = statuses["S_door"]
    local_status = combine_statuses(statuses["S_fleet_side"], statuses["S_fleet"])
    system_status = combine_statuses(statuses["S_global_side"], statuses["S_global"])
    point_status = combine_statuses(door_status, local_status, system_status)
    door_trend_status = trend_statuses["S_door"]
    local_trend_status = combine_ewma_statuses(
        trend_statuses["S_fleet_side"], trend_statuses["S_fleet"]
    )
    system_trend_status = combine_ewma_statuses(
        trend_statuses["S_global_side"], trend_statuses["S_global"]
    )
    point_inspection_statuses = {"SLOW_ANOMALY", "FAST_ANOMALY"}
    inspection_required = (
        door_status in point_inspection_statuses
        or local_status in point_inspection_statuses
        or door_trend_status == "TREND_ANOMALY"
        or local_trend_status == "TREND_ANOMALY"
    )
    system_review_required = (
        system_status in point_inspection_statuses
        or system_trend_status == "TREND_ANOMALY"
    )
    summary = {
        "fleet_id": args.fleet_id,
        "car_no": args.car_no,
        "door_no": args.door_no,
        "detect_date": detect_date,
        "S_door_operational": operational_scores["S_door"],
        "S_local_operational": s_local,
        "S_system_operational": s_system,
        "S_final": s_final,
        "door_status": door_status,
        "local_status": local_status,
        "system_status": system_status,
        "point_status": point_status,
        "door_trend_status": door_trend_status,
        "local_trend_status": local_trend_status,
        "system_trend_status": system_trend_status,
        "inspection_required": inspection_required,
        "system_review_required": system_review_required,
        "cause_type": classify_cause(statuses, door_trend_status, local_trend_status, system_trend_status),
    }
    return result, summary, specs


def combine_statuses(*statuses: str) -> str:
    return max(statuses, key=lambda status: STATUS_PRIORITY.get(status, -1))


def classify_cause(
    statuses: dict[str, str],
    door_trend_status: str,
    local_trend_status: str,
    system_trend_status: str,
) -> str:
    door = statuses["S_door"]
    fleet_side = statuses["S_fleet_side"]
    fleet = statuses["S_fleet"]
    global_side = statuses["S_global_side"]
    global_all = statuses["S_global"]

    if door == "FAST_ANOMALY":
        return "FAST_ANOMALY: door opening time is faster than 6.35 seconds"
    if door == "SLOW_ANOMALY":
        return "SLOW_ANOMALY: individual door exceeded both ARIMA upper CI and 6.65 seconds"
    if fleet_side == "FAST_ANOMALY" or fleet == "FAST_ANOMALY":
        return "FAST_ANOMALY: fleet or fleet-side opening time is faster than 6.35 seconds"
    if fleet_side == "SLOW_ANOMALY" or fleet == "SLOW_ANOMALY":
        return "SLOW_ANOMALY: fleet or fleet-side exceeded both ARIMA upper CI and 6.65 seconds"
    if global_side == "FAST_ANOMALY" or global_all == "FAST_ANOMALY":
        return "FAST_ANOMALY: global opening time is faster than 6.35 seconds"
    if global_side == "SLOW_ANOMALY" or global_all == "SLOW_ANOMALY":
        return "SLOW_ANOMALY: global exceeded both ARIMA upper CI and 6.65 seconds"
    if door == "UPPER_BASELINE_WATCH":
        return "UPPER_BASELINE_WATCH: door exceeded 6.65 seconds but is ARIMA-expected"
    if fleet_side == "UPPER_BASELINE_WATCH" or fleet == "UPPER_BASELINE_WATCH":
        return "UPPER_BASELINE_WATCH: fleet or fleet-side exceeded 6.65 seconds but is ARIMA-expected"
    if global_side == "UPPER_BASELINE_WATCH" or global_all == "UPPER_BASELINE_WATCH":
        return "UPPER_BASELINE_WATCH: global exceeded 6.65 seconds but is ARIMA-expected"

    # EWMA gradual deterioration interpretation remains separate from the
    # one-day point anomaly interpretation. It is used when the point guardrail
    # did not already explain the case.
    if door_trend_status == "TREND_ANOMALY":
        return "individual door gradual deterioration candidate"
    if local_trend_status == "TREND_ANOMALY":
        return "fleet or fleet-side gradual deterioration candidate"
    if system_trend_status == "TREND_ANOMALY":
        return "global gradual shift or calculation-change candidate"
    if (
        door_trend_status == "TREND_WATCH"
        or local_trend_status == "TREND_WATCH"
        or system_trend_status == "TREND_WATCH"
    ):
        return "gradual trend watch"
    if "STATISTICAL_SHIFT" in statuses.values():
        return "minor statistical shift"
    return "normal"


def print_report(result: pd.DataFrame, summary: dict) -> None:
    cols = [
        "score_name",
        "actual",
        "forecast",
        "se",
        "upper_ci",
        "upper_z",
        "residual",
        "residual_z",
        "ewma_input_z",
        "ewma_z",
        "ewma_watch_limit",
        "ewma_anomaly_limit",
        "recent_watch_exceed_count",
        "trend_status",
        "forecast_delta_seconds",
        "excess_over_ci_seconds",
        "absolute_upper_limit",
        "absolute_lower_limit",
        "absolute_upper_excess_seconds",
        "absolute_lower_excess_seconds",
        "statistical_score",
        "slow_score",
        "fast_score",
        "point_operational_score",
        "operational_score",
        "arima_upper_exceed",
        "absolute_upper_exceed",
        "absolute_lower_exceed",
        "point_status",
        "inspection_required",
        "model_order",
        "train_days",
    ]
    display = result[cols].copy()
    for col in [
        "actual",
        "forecast",
        "se",
        "upper_ci",
        "upper_z",
        "residual",
        "residual_z",
        "ewma_input_z",
        "ewma_z",
        "ewma_watch_limit",
        "ewma_anomaly_limit",
        "forecast_delta_seconds",
        "excess_over_ci_seconds",
        "absolute_upper_limit",
        "absolute_lower_limit",
        "absolute_upper_excess_seconds",
        "absolute_lower_excess_seconds",
        "statistical_score",
        "slow_score",
        "fast_score",
        "point_operational_score",
        "operational_score",
    ]:
        display[col] = display[col].astype(float).round(4)

    print("\n=== Hierarchy scores ===")
    print(display.to_string(index=False))
    print("\n=== Final result ===")
    print(
        f"fleet={summary['fleet_id']}, car={summary['car_no']}, door={summary['door_no']}, "
        f"date={summary['detect_date']}"
    )
    print(
        f"S_door_operational={summary['S_door_operational']:.1f}, "
        f"S_local_operational={summary['S_local_operational']:.1f}, "
        f"S_system_operational={summary['S_system_operational']:.1f}, "
        f"S_final={summary['S_final']:.1f}"
    )
    print(
        f"door_status={summary['door_status']}, "
        f"local_status={summary['local_status']}, "
        f"system_status={summary['system_status']}"
    )
    print(
        f"point_status={summary['point_status']}, "
        f"door_trend_status={summary['door_trend_status']}, "
        f"local_trend_status={summary['local_trend_status']}, "
        f"system_trend_status={summary['system_trend_status']}"
    )
    print(
        f"inspection_required={summary['inspection_required']}, "
        f"system_review_required={summary['system_review_required']}"
    )
    print(f"cause_type: {summary['cause_type']}")


def plot_diagnostics(
    specs: list[SeriesSpec],
    result: pd.DataFrame,
    args: argparse.Namespace,
    auto_arima,
    save_dir: Path | None = None,
    show: bool = False,
) -> None:
    try:
        import matplotlib.pyplot as plt
    except ImportError as exc:
        raise SystemExit("Install matplotlib to use --plot or --save-dir.") from exc

    if save_dir:
        save_dir.mkdir(parents=True, exist_ok=True)
    result_by_level = {row["level"]: row for row in result.to_dict("records")}
    for spec in specs:
        row = result_by_level[spec.level]
        ts = spec.data.sort_values("oper_date")
        fig, ax = plt.subplots(figsize=(12, 4.5))
        ax.plot(ts["oper_date"], ts["y"], color="#244a84", linewidth=1.8, label="actual")
        ax.scatter([row["detect_date"]], [row["actual"]], color="#c42033", s=50, zorder=5, label="target day")
        ax.scatter([row["detect_date"]], [row["forecast"]], color="#d16f1d", s=45, zorder=5, label="one-step forecast")
        ax.vlines(
            row["detect_date"],
            row["lower_ci"],
            row["upper_ci"],
            color="#d16f1d",
            linewidth=3,
            alpha=0.45,
            label=f"{row['prediction_interval']} PI",
        )
        ax.set_title(
            f"{row['score_name']} {row['status']} "
            f"operational={row['operational_score']:.1f}: {row['description']}"
        )
        ax.set_xlabel("date")
        ax.set_ylabel("dcu_open_time mean")
        ax.grid(True, alpha=0.25)
        ax.legend(loc="best")
        fig.autofmt_xdate()
        fig.tight_layout()
        if save_dir:
            fig.savefig(save_dir / f"{row['score_name']}.png", dpi=160)
        if show:
            plt.show()
        plt.close(fig)

        ewma_frame = build_ewma_plot_frame(spec, row["detect_date"], row, args, auto_arima)
        if ewma_frame.empty:
            continue
        fig, ax = plt.subplots(figsize=(12, 4.5))
        ax.plot(
            ewma_frame["oper_date"],
            ewma_frame["residual_z"],
            color="#6b7280",
            linewidth=1.2,
            alpha=0.8,
            label="residual_z",
        )
        ax.plot(
            ewma_frame["oper_date"],
            ewma_frame["ewma_z"],
            color="#244a84",
            linewidth=2.0,
            label="ewma_z",
        )
        if np.isfinite(row["ewma_watch_limit"]):
            ax.axhline(row["ewma_watch_limit"], color="#d16f1d", linestyle="--", linewidth=1.3, label="watch limit")
        if np.isfinite(row["ewma_anomaly_limit"]):
            ax.axhline(row["ewma_anomaly_limit"], color="#c42033", linestyle="--", linewidth=1.3, label="anomaly limit")
        target = ewma_frame[ewma_frame["phase"] == "target"]
        ax.scatter(target["oper_date"], target["ewma_z"], color="#c42033", s=50, zorder=5, label="target ewma")
        ax.set_title(f"{row['score_name']} EWMA {row['trend_status']}: {row['description']}")
        ax.set_xlabel("date")
        ax.set_ylabel("z")
        ax.grid(True, alpha=0.25)
        ax.legend(loc="best")
        fig.autofmt_xdate()
        fig.tight_layout()
        if save_dir:
            fig.savefig(save_dir / f"{row['score_name']}_ewma.png", dpi=160)
        if show:
            plt.show()
        plt.close(fig)


def main() -> int:
    args = parse_args()
    if not (0.001 <= args.alpha <= 0.2):
        raise SystemExit("--alpha must be between 0.001 and 0.2")
    validate_guardrail_examples()
    if Path(sys.executable).resolve() == PYTHON312_EXE.resolve() or args.no_python_redirect:
        print("Guardrail examples passed.")
    df = load_data(args)
    result, summary, specs = score_door_day(df, args)
    print_report(result, summary)

    if args.save_dir:
        args.save_dir.mkdir(parents=True, exist_ok=True)
        date_text = str(summary["detect_date"]).replace("-", "")
        stem = f"fleet{args.fleet_id}_car{args.car_no}_door{args.door_no}_{date_text}"
        result.to_csv(args.save_dir / f"{stem}_hierarchy_scores.csv", index=False, encoding="utf-8-sig")
        pd.DataFrame([summary]).to_csv(args.save_dir / f"{stem}_final_score.csv", index=False, encoding="utf-8-sig")
        print(f"\nSaved CSV files to: {args.save_dir}")

    if args.plot or args.save_dir:
        plot_diagnostics(
            specs,
            result,
            args,
            require_auto_arima(),
            save_dir=args.save_dir if args.save_dir else None,
            show=args.plot,
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
