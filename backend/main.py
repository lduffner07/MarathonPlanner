"""Run with python -m uvicorn backend.main:app --reload."""
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from long_run_planner import InfeasibleSchedule
from .repository import Conflict, MemoryRepository, NotFound
from .routes import router
from .schemas import Problem


def create_app() -> FastAPI:
    app = FastAPI(title="Marathon Planner", version="1.0", description=(
        "Local, temporary runner plans. Distances in miles. No authentication. "
        "Planning constraints do not establish medical readiness."))
    app.state.repository = MemoryRepository()
    app.add_middleware(CORSMiddleware, allow_origins=[
        "http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:3000"],
        allow_methods=["GET", "POST", "DELETE"], allow_headers=["Content-Type"])

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError):
        fields = [".".join(map(str, e["loc"])) + ": " + e["msg"] for e in exc.errors()]
        return JSONResponse(Problem(code="invalid_request", message="Check the request fields.",
                                    fields=fields).model_dump(), status_code=422)

    def register(error, status, code):
        @app.exception_handler(error)
        async def handle(request: Request, exc: Exception):
            message = str(exc) if status != 500 else "Unexpected server error."
            return JSONResponse(Problem(code=code, message=message).model_dump(), status_code=status)

    register(NotFound, 404, "not_found")
    register(Conflict, 409, "conflict")
    register(InfeasibleSchedule, 422, "infeasible_schedule")
    register(ValueError, 422, "invalid_input")
    register(TypeError, 422, "invalid_type")
    register(Exception, 500, "internal_error")

    @app.get("/health")
    def health() -> dict[str, str]:
        """Check that this server is running."""
        return {"status": "ok"}

    app.include_router(router)
    return app


app = create_app()
