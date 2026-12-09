"""Web panel -> bot (`/api/internal/*`): kalitsiz/noto'g'ri kalit -> 403, to'g'ri kalit -> "Web panel"
admin sifatida o'tadi, kalit oddiy `/api/*` yo'lini ochmaydi (u yerda initData kerak), ichki yo'llar
ro'yxati — jarima bekor qilish, sozlama/guruh va vazifa berish/boshqarish (panel.py). Bazaga ulanmaydi. `python tests/test_internal.py`.
"""

import asyncio
import os
import sys
from pathlib import Path

os.environ.setdefault("BOT_TOKEN", "123456:TEST")
os.environ["DATABASE_URL"] = "postgresql://u:p@127.0.0.1:1/x"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import aiohttp  # noqa: E402
from aiohttp import web  # noqa: E402

import webapp  # noqa: E402


async def whoami(request):
    me = request["me"]
    return web.json_response({"id": me.id, "role": me.role, "name": me.full_name})


async def _run() -> None:
    app = web.Application(middlewares=[webapp.auth])
    app.router.add_post("/api/internal/x", whoami)
    app.router.add_post("/api/y", whoami)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, host="127.0.0.1", port=0)
    await site.start()
    url = f"http://127.0.0.1:{runner.addresses[0][1]}"
    good = {webapp.INTERNAL_HEADER: webapp.internal_key(os.environ["DATABASE_URL"])}
    try:
        async with aiohttp.ClientSession() as s:
            async def call(path, headers=None):
                async with s.post(url + path, headers=headers) as r:
                    return r.status, (await r.json() if r.status == 200 else None)

            assert (await call("/api/internal/x"))[0] == 403
            assert (await call("/api/internal/x", {webapp.INTERNAL_HEADER: "x" * 64}))[0] == 403
            assert (await call("/api/internal/x", {webapp.INTERNAL_HEADER: os.environ["DATABASE_URL"]}))[0] == 403
            assert await call("/api/internal/x", good) == (200, {"id": None, "role": "admin", "name": "Web panel"})
            assert (await call("/api/y", good))[0] == 401  # kalit oddiy API'ni ochmaydi
    finally:
        await runner.cleanup()

    internal = {r.canonical: r for r in webapp.create_app().router.resources() if r.canonical.startswith("/api/internal")}
    assert set(internal) == {"/api/internal/penalties/{id}/cancel", "/api/internal/settings", "/api/internal/groups",
                             "/api/internal/groups/{id}", "/api/internal/options", "/api/internal/tasks",
                             *(f"/api/internal/tasks/{{id}}/{a}" for a in ("approve", "back", "cancel", "deadline",
                                                                          "reassign"))}, internal
    assert [x.handler for x in internal["/api/internal/penalties/{id}/cancel"]] == [webapp.cancel_penalty]
    # sozlama va guruh — Mini App'ning O'SHA handlerlari (admin tekshiruvi bilan)
    handlers_of = lambda path: sorted({x.handler.__name__ for r in webapp.create_app().router.resources()  # noqa: E731
                                      if r.canonical == path for x in r})
    assert handlers_of("/api/internal/settings") == ["get_settings", "put_settings"]
    assert handlers_of("/api/internal/groups/{id}") == ["delete_group"]
    print("test_internal: OK")


if __name__ == "__main__":
    asyncio.run(_run())
