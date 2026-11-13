
import json
from pathlib import Path
import csv


def load_quality_instances(
    folder_path,
    input_field="detailed_description"
):

    folder_path = Path(
        folder_path
    )

    samples = []

    paths = (
        [folder_path]
        if folder_path.is_file()
        else sorted(folder_path.glob("*.json"))
    )

    for json_file in paths:

        if json_file.suffix.lower() == ".csv":
            with json_file.open(newline="", encoding="utf-8") as f:
                records = list(csv.DictReader(f))
        else:
            with open(json_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            records = data if isinstance(data, list) else [data]

        for index, data in enumerate(records):
            if not data.get(input_field):
                continue

            samples.append({
                "id": data.get("id", data.get("origin", f"sample_{index}")),
                "input": data[input_field],
                "target": data["sysml_model"],
                "origin": data.get("origin", ""),
                "file": json_file.name,
            })

    return samples