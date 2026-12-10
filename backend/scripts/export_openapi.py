"""Write each app's OpenAPI schema to frontend/openapi.<app>.json without starting a server."""

import json
import pathlib
import sys

from app import admin_api, user_api

FRONTEND = pathlib.Path(__file__).parents[2] / "frontend"
directory = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else FRONTEND
for name, app in (("admin", admin_api.create_app()), ("user", user_api.create_app())):
    output_path = directory / f"openapi.{name}.json"
    output_path.write_text(json.dumps(app.openapi(), indent=2) + "\n")
    print(f"Wrote {output_path}")
