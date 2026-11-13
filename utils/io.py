import json
from pathlib import Path
import pandas as pd


def load_data(path):
    path_obj = Path(path)

    if path_obj.suffix == ".json":
        with open(path_obj, "r", encoding="utf-8") as f:
            data = json.load(f)

        if data and "input" in data[0]:
            return data

        return [
            {
                "id": item.get("id", f"sample_{i}"),
                "input": item.get("input", item.get("prompt", "")),
                "target": item.get("target", item.get("sysml_model", "")),
            }
            for i, item in enumerate(data)
        ]

    if path_obj.suffix == ".csv":
        df = pd.read_csv(path_obj)

        required_cols = ["user_prompt", "sysml_model"]
        for col in required_cols:
            if col not in df.columns:
                raise ValueError(f"Missing column '{col}' in CSV")

        data = []
        for i, row in df.iterrows():
            data.append({
                "id": str(row.get("origin", f"sample_{i}")),
                "origin": str(row.get("origin", "")),
                "input": "" if pd.isna(row["user_prompt"]) else str(row["user_prompt"]),
                "target": "" if pd.isna(row["sysml_model"]) else str(row["sysml_model"]),
            })

        return data

    raise ValueError(f"Unsupported file format: {path_obj.suffix}")


def save_json(data, path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)