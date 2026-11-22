"""P9: drive emulator WebView via CDP, then adb screencap helpers print status."""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "phase-reports" / "P09"
ADB = Path(r"C:\tools\android-sdk\platform-tools\adb.exe")


def adb(*args: str) -> None:
    subprocess.check_call([str(ADB), *args])


def pull(name: str) -> None:
    remote = f"/sdcard/{name}"
    adb("shell", "screencap", "-p", remote)
    adb("pull", remote, str(OUT / name))


async def cdp_eval(ws, expression: str, await_promise: bool = False, msg_id: int = 1):
    import websockets  # noqa: F401

    payload = {
        "id": msg_id,
        "method": "Runtime.evaluate",
        "params": {
            "expression": expression,
            "awaitPromise": await_promise,
            "returnByValue": True,
        },
    }
    await ws.send(json.dumps(payload))
    while True:
        raw = json.loads(await ws.recv())
        if raw.get("id") == msg_id:
            return raw


async def main() -> int:
    try:
        import websockets
    except ImportError:
        subprocess.check_call([sys.executable, "-m", "pip", "install", "websockets", "-q"])
        import websockets

    OUT.mkdir(parents=True, exist_ok=True)
    pages = json.load(urllib.request.urlopen("http://127.0.0.1:9222/json"))
    ws_url = pages[0]["webSocketDebuggerUrl"]

    async with websockets.connect(ws_url) as ws:
        r = await cdp_eval(
            ws,
            "refreshProject().then(d=>({rev:d.rev,clips:(d.timeline&&d.timeline.timeline.video||[]).length,hasReport:!!d.report})).catch(e=>String(e))",
            await_promise=True,
            msg_id=1,
        )
        print("refresh", r.get("result", {}).get("result", {}).get("value"))

        await cdp_eval(
            ws,
            "document.getElementById('coverage-box').scrollIntoView({block:'start'}); 'ok'",
            msg_id=2,
        )
        await asyncio.sleep(0.4)
        pull("03-coverage-why.png")
        print("saved 03-coverage-why.png")

        await cdp_eval(
            ws,
            "document.getElementById('timeline-box').scrollIntoView({block:'start'}); 'ok'",
            msg_id=3,
        )
        await asyncio.sleep(0.4)
        pull("03b-why.png")
        print("saved 03b-why.png")

        # preview patch
        r = await cdp_eval(
            ws,
            "runPatch(false).then(()=>({ok:true,text:document.getElementById('preview-box').textContent.slice(0,180)})).catch(e=>String(e))",
            await_promise=True,
            msg_id=4,
        )
        print("preview", r.get("result", {}).get("result", {}).get("value"))
        await cdp_eval(
            ws,
            "document.getElementById('preview-box').scrollIntoView({block:'center'}); 'ok'",
            msg_id=5,
        )
        await asyncio.sleep(0.4)
        pull("04-preview.png")
        print("saved 04-preview.png")

        # apply + partial render
        r = await cdp_eval(
            ws,
            "(async()=>{await runPatch(true); await runRender('partial'); return {rev:(await api('GET',`/projects/${pid()}`)).rev};})()",
            await_promise=True,
            msg_id=6,
        )
        print("render", r.get("result", {}).get("result", {}).get("value"))
        await cdp_eval(
            ws,
            "document.getElementById('sec-render').scrollIntoView({block:'start'}); 'ok'",
            msg_id=7,
        )
        await asyncio.sleep(0.5)
        pull("05-render.png")
        print("saved 05-render.png")

        # rollback
        r = await cdp_eval(
            ws,
            "(async()=>{const r=await api('POST',`/projects/${pid()}/rollback`,{to_rev:1}); await refreshProject(); return r;})()",
            await_promise=True,
            msg_id=8,
        )
        print("rollback", r.get("result", {}).get("result", {}).get("value"))
        await cdp_eval(
            ws,
            "document.getElementById('coverage-box').scrollIntoView({block:'center'}); 'ok'",
            msg_id=9,
        )
        await asyncio.sleep(0.4)
        pull("06-rollback.png")
        print("saved 06-rollback.png")

    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
