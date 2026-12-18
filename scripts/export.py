from pathlib import Path
import yaml
from gotham.main import app

Path("openapi.yaml").write_text(
    yaml.safe_dump(app.openapi(), allow_unicode=True, sort_keys=False), encoding="utf-8"
)
