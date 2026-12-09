from fastapi import FastAPI

app = FastAPI(
	title="StaffAI API",
	description="AI Workforce Platform for Small and Medium Businesses",
	version="0.1.0",
)


@app.get("/")
async def read_root() -> dict[str, str]:
	return {
        "name": "StaffAI API",
        "version": "0.1.0",
        "status": "running"
    }


@app.get("/health")
async def health_check() -> dict[str, str]:
	return {"status": "ok"}
