from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.tasks.scheduler import scheduler_lifespan


def create_app() -> FastAPI:
    settings = get_settings()

    application = FastAPI(
        title="LaundroMatOps",
        description="Laundromat Operations Platform — continuous reconciliation for operators",
        version="0.1.0",
        debug=settings.debug,
        lifespan=scheduler_lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=["*"] if settings.debug else [],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Import and mount routers
    from app.api.routes_ingest import router as ingest_router
    from app.api.routes_recon import router as recon_router
    from app.api.routes_dashboard import router as dashboard_router
    from app.api.routes_export import router as export_router
    from app.ingest.webhook import router as webhook_router

    application.include_router(webhook_router, prefix="/webhooks", tags=["webhooks"])
    application.include_router(ingest_router, prefix="/api/v1/ingest", tags=["ingestion"])
    application.include_router(recon_router, prefix="/api/v1/recon", tags=["reconciliation"])
    application.include_router(dashboard_router, prefix="/api/v1/dashboard", tags=["dashboard"])
    application.include_router(export_router, prefix="/api/v1/export", tags=["export"])

    # Serve frontend static files
    application.mount("/static", StaticFiles(directory="frontend"), name="static")

    @application.get("/health")
    async def health_check():
        return {"status": "ok", "service": "laundromat-ops"}

    return application


app = create_app()
