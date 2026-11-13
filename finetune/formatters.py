from pathlib import Path
import pandas as pd
from datasets import Dataset


def load_finetune_dataset(
    path: str,
    input_col: str = "user_prompt",
    target_col: str = "sysmlcode",
) -> Dataset:
    path_obj = Path(path)
    if path_obj.suffix.lower() != ".csv":
        raise ValueError("Only CSV is supported in this starter code.")

    df = pd.read_csv(path_obj)

    for col in [input_col, target_col]:
        if col not in df.columns:
            raise ValueError(f"Missing required column: {col}")

    df = df[[input_col, target_col]].dropna()
    df = df.rename(columns={input_col: "input", target_col: "target"})
    df["input"] = df["input"].astype(str)
    df["target"] = df["target"].astype(str)

    return Dataset.from_pandas(df, preserve_index=False)