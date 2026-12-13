"""``uvicorn app.admin_api.main:app``"""

from app import admin_api

app = admin_api.create_app()
