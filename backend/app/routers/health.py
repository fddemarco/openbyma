import fastapi
import pydantic

router = fastapi.APIRouter(tags=["health"])


class Health(pydantic.BaseModel):
    status: str


@router.get("/health")
def health() -> Health:
    return Health(status="ok")
