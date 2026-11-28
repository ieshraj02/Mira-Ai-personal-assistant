"""Serve the built web app from the API process, so one URL works for browser, desktop and phone.

Enabled when MIRA_WEB_DIR points at the frontend's `dist` folder (the Docker image does this).
Real files are served as they are; any other non-API path returns index.html so client-side
routes like /tasks survive a reload.
"""

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse


def mount_web(app: FastAPI, web_dir: str) -> bool:
    root = Path(web_dir).resolve()
    index = root / "index.html"
    if not index.is_file():
        return False

    @app.get("/{path:path}", include_in_schema=False)
    async def web(path: str):
        if path == "api" or path.startswith("api/"):
            raise HTTPException(404, "Not found.")
        target = (root / path).resolve()
        if path and target.is_file() and target.is_relative_to(root):
            # Vite fingerprints everything under assets/, so it can be cached for good.
            immutable = target.parent == root / "assets"
            headers = {"Cache-Control": "public, max-age=31536000, immutable"} if immutable else {}
            return FileResponse(target, headers=headers)
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    return True
