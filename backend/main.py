import sys
from pathlib import Path
import pandas as pd
import numpy as np
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional, List, Dict, Any

# Add parent directory to sys.path to import dcu_open_time_autoarima_anomaly
PARENT_DIR = Path(__file__).resolve().parent.parent
sys.path.append(str(PARENT_DIR))

import dcu_open_time_autoarima_anomaly as detector

app = FastAPI(title="Door Anomaly Detection API")

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Global data cache
DATA_CACHE: Optional[pd.DataFrame] = None

def get_data() -> pd.DataFrame:
    global DATA_CACHE
    if DATA_CACHE is None:
        # Create dummy Namespace to match original args parser
        class DummyArgs:
            source = "csv"
            csv = detector.DEFAULT_CSV
            pg_url = None
            table = "dcu_open_time_stats_daily"
        
        args = DummyArgs()
        DATA_CACHE = detector.load_data(args)
    return DATA_CACHE

@app.get("/api/meta")
def get_metadata():
    try:
        df = get_data()
        
        # Get list of unique dates
        unique_dates = sorted(df["oper_date"].unique())
        str_dates = [d.strftime("%Y-%m-%d") for d in unique_dates]
        
        # Build hierarchy tree: fleet_id -> car_no -> door_no
        hierarchy = {}
        for _, row in df[["fleet_id", "car_no", "door_no"]].drop_duplicates().iterrows():
            f = int(row["fleet_id"])
            c = int(row["car_no"])
            d = int(row["door_no"])
            
            if f not in hierarchy:
                hierarchy[f] = {}
            if c not in hierarchy[f]:
                hierarchy[f][c] = []
            if d not in hierarchy[f][c]:
                hierarchy[f][c].append(d)
                
        # Sort keys and values
        sorted_hierarchy = []
        for f in sorted(hierarchy.keys()):
            cars = []
            for c in sorted(hierarchy[f].keys()):
                cars.append({
                    "car_no": c,
                    "doors": sorted(hierarchy[f][c])
                })
            sorted_hierarchy.append({
                "fleet_id": f,
                "cars": cars
            })
            
        return {
            "dates": str_dates,
            "hierarchy": sorted_hierarchy,
            "min_date": str_dates[0] if str_dates else None,
            "max_date": str_dates[-1] if str_dates else None
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

class DetectionRequest(BaseModel):
    fleet_id: int
    car_no: int
    door_no: int
    detect_date: str
    alpha: float = 0.01
    score_scale: float = 25.0
    side_rule: str = "halves"

# Global detection cache to store calculations
DETECTION_CACHE: Dict[tuple, Dict[str, Any]] = {}

@app.post("/api/detect")
def run_detection(req: DetectionRequest):
    try:
        # Check cache first
        cache_key = (req.fleet_id, req.car_no, req.door_no, req.detect_date, req.alpha, req.side_rule)
        if cache_key in DETECTION_CACHE:
            return DETECTION_CACHE[cache_key]

        df = get_data()
        
        # Build temporary args Namespace
        class TempArgs:
            source = "csv"
            csv = detector.DEFAULT_CSV
            pg_url = None
            table = "dcu_open_time_stats_daily"
            fleet_id = req.fleet_id
            car_no = req.car_no
            door_no = req.door_no
            date = req.detect_date
            side_rule = req.side_rule
            aggregate = "weighted"
            alpha = req.alpha
            score_scale = req.score_scale
            max_p = 2
            max_q = 2
            max_d = 1
            seasonal = False
            m = 7
            plot = False
            save_dir = None
        
        args = TempArgs()
        auto_arima = detector.require_auto_arima()
        
        # 1. Run hierarchical scoring
        result_df, summary, specs = detector.score_door_day(df, args)
        
        # Convert summary keys for JSON serialization
        json_summary = {}
        for k, v in summary.items():
            if isinstance(v, (int, np.integer, np.int64)):
                json_summary[k] = int(v)
            elif isinstance(v, (float, np.floating, np.float64)):
                json_summary[k] = float(v)
            elif isinstance(v, (pd.Timestamp, pd.Period)):
                json_summary[k] = str(v)
            elif isinstance(v, (bool, np.bool_)):
                json_summary[k] = bool(v)
            else:
                json_summary[k] = str(v)
                
        # 2. Extract series details for visualization
        series_data = {}
        target_date_obj = pd.to_datetime(req.detect_date).date()
        
        for spec in specs:
            spec_df = spec.data.copy().sort_values("oper_date").reset_index(drop=True)
            detect_idx_matches = spec_df.index[spec_df["oper_date"] == target_date_obj].tolist()
            if not detect_idx_matches:
                continue
                
            detect_idx = detect_idx_matches[0]
            start_idx = max(0, detect_idx - 60) # Last 60 days
            plot_slice = spec_df.iloc[start_idx : detect_idx + 1].copy()
            
            # Get EWMA plot frame for walk-forward values
            ewma_frame = detector.build_ewma_plot_frame(spec, target_date_obj, result_df[result_df["level"] == spec.level].iloc[0].to_dict(), args, auto_arima)
            
            # Combine spec data and ewma data
            plot_slice["oper_date_str"] = plot_slice["oper_date"].apply(lambda x: x.strftime("%Y-%m-%d"))
            if not ewma_frame.empty:
                ewma_frame["oper_date_str"] = ewma_frame["oper_date"].apply(lambda x: x.strftime("%Y-%m-%d") if hasattr(x, 'strftime') else str(x))
                merged = pd.merge(
                    plot_slice, 
                    ewma_frame[["oper_date_str", "residual_z", "ewma_z", "forecast", "upper_ci"]], 
                    on="oper_date_str", 
                    how="left"
                )
            else:
                merged = plot_slice.assign(residual_z=np.nan, ewma_z=np.nan, forecast=np.nan, upper_ci=np.nan)
                
            # Replace NaNs with None for JSON compatibility
            merged = merged.replace({np.nan: None})
            
            records = []
            for _, r in merged.iterrows():
                records.append({
                    "date": r["oper_date_str"],
                    "actual": r["y"],
                    "residual_z": r["residual_z"],
                    "ewma_z": r["ewma_z"],
                    "forecast": r["forecast"],
                    "upper_ci": r["upper_ci"]
                })
                
            # Add predictions metadata for the final target day
            level_row = result_df[result_df["level"] == spec.level].iloc[0].to_dict()
            
            # Convert NaN to None in level_row
            clean_level_row = {}
            for k, v in level_row.items():
                if isinstance(v, float) and np.isnan(v):
                    clean_level_row[k] = None
                elif isinstance(v, (int, np.integer, np.int64)):
                    clean_level_row[k] = int(v)
                elif isinstance(v, (float, np.floating, np.float64)):
                    clean_level_row[k] = float(v)
                elif isinstance(v, (bool, np.bool_)):
                    clean_level_row[k] = bool(v)
                else:
                    clean_level_row[k] = v
            
            series_data[spec.level] = {
                "history": records,
                "metrics": clean_level_row
            }
            
        response_dict = {
            "summary": json_summary,
            "series": series_data
        }
        DETECTION_CACHE[cache_key] = response_dict
        return response_dict
        
    except ValueError as ve:
        # Expected value validation error (e.g. missing date data)
        raise HTTPException(status_code=400, detail=f"선택하신 날짜({req.detect_date})에 해당하는 출입문 관측 데이터가 존재하지 않습니다. 데이터가 있는 다른 날짜를 선택해 주세요. (상세 에러: {str(ve)})")
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"알고리즘 연산 중 서버 오류 발생: {str(e)}")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
