from pathlib import Path

import yaml

from gotham.main import app


destination = Path(__file__).resolve().parents[1] / "openapi.yaml"
destination.write_text(
    yaml.safe_dump(app.openapi(), allow_unicode=True, sort_keys=False), encoding="utf-8"
)
