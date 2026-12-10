"""Write the OpenAPI schema to frontend/openapi.json without starting a server."""

import json
import pathlib
import sys

from app import main

DEFAULT = pathlib.Path(__file__).parents[2] / "frontend" / "openapi.json"
output_path = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT
output_path.write_text(json.dumps(main.app.openapi(), indent=2) + "\n")
print(f"Wrote {output_path}")
