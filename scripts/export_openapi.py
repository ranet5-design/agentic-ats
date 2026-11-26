"""Export the OpenAPI 3.1 contract to docs/openapi.json."""
import json
import sys
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.main import app  # noqa: E402

spec = app.openapi()
spec["components"].setdefault("securitySchemes", {})["bearerAuth"] = {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"}
spec["security"] = [{"bearerAuth": []}]
(ROOT / "docs" / "openapi.json").write_text(json.dumps(spec, indent=2), encoding="utf-8")
print(spec["openapi"], len(spec["paths"]), "paths")
