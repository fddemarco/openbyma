"""``uvicorn app.user_api.main:app``"""

from app import user_api

app = user_api.create_app()
