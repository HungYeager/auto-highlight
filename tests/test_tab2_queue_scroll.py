import http.server
import json
import socketserver
import threading
from functools import partial
from pathlib import Path

import pytest

playwright_sync = pytest.importorskip("playwright.sync_api")

DIST_DIR = Path(__file__).resolve().parent.parent / "web" / "dist"


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


@pytest.mark.skipif(not (DIST_DIR / "index.html").exists(), reason="web/dist not built")
def test_tab2_queue_list_scrolls_to_last_item_without_clipping():
    """Ensure the last clips in Tab 2's VirtualList are never covered by bottom export buttons."""
    handler = partial(_QuietHandler, directory=str(DIST_DIR))
    httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()

    clips = [
        {
            "clip_path": f"C:/videos/clip_{i:03d}.mp4",
            "title": f"Clip #{i:02d} - Bodycam" + (" [LAST_CLIP_MARKER]" if i == 30 else ""),
            "title_error": (i == 2),
            "file_valid": (i != 3),
            "state": {},
        }
        for i in range(1, 31)
    ]
    batches = [
        {"id": "b1", "name": "Cụm 1", "count": 30, "output_folder": "D:/Exports"},
        {"id": "b2", "name": "Cụm 2", "count": 100},
        {"id": "b3", "name": "Cụm 3", "count": 120},
        {"id": "b4", "name": "Cụm 4", "count": 116},
    ]

    try:
        with playwright_sync.sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            for vp_h in (900, 768):
                page = browser.new_page(viewport={"width": 1440, "height": vp_h})

                def handle_api(route):
                    url = route.request.url
                    if "/api/edit_queue" in url:
                        route.fulfill(status=200, content_type="application/json", body=json.dumps({"clips": clips}))
                    elif "/api/batches" in url:
                        route.fulfill(
                            status=200,
                            content_type="application/json",
                            body=json.dumps({"batches": batches, "active_batch_id": "b1"}),
                        )
                    elif "/api/videos" in url:
                        route.fulfill(status=200, content_type="application/json", body=json.dumps({"videos": [], "is_analyzing": False}))
                    elif "/api/export/status" in url:
                        route.fulfill(status=200, content_type="application/json", body=json.dumps({"status": "idle", "completed": 0, "total": 0, "current": ""}))
                    elif "/api/config" in url:
                        route.fulfill(status=200, content_type="application/json", body=json.dumps({"api_keys": [], "output_folder": "", "saved_prompts": {"p1": "abc"}}))
                    elif "/api/events" in url:
                        route.fulfill(status=200, content_type="text/event-stream", body="data: {}\n\n")
                    else:
                        route.fulfill(status=200, content_type="application/json", body=json.dumps({}))

                page.route("**/api/**", handle_api)
                page_errors = []
                page.on("pageerror", lambda err: page_errors.append(str(err)))
                page.goto(f"http://127.0.0.1:{port}/", wait_until="domcontentloaded")
                page.locator('[data-testid="tab-edit"]').click()
                page.wait_for_selector("text=Xuất cụm hiện tại")

                for rail_id in ["title", "subtitle", "visual", "overlay", "audio", "export"]:
                    page.locator(f'[data-testid="inspector-tab-{rail_id}"]').click()
                    page.wait_for_timeout(40)
                page.locator('[data-testid="inspector-tab-title"]').click()
                page.wait_for_timeout(40)
                assert not page_errors, f"Uncaught JS errors when switching rail tabs: {page_errors}"

                page.evaluate(
                    """() => {
                    const exportBtn = Array.from(document.querySelectorAll('button'))
                      .find(b => b.textContent.includes('Xuất cụm hiện tại'));
                    const listWrapper = exportBtn.parentElement.previousElementSibling;
                    const scrollEl = listWrapper.querySelector('[style*="overflow-y"]') || listWrapper.firstElementChild;
                    scrollEl.scrollTop = scrollEl.scrollHeight;
                }"""
                )
                page.wait_for_timeout(80)

                result = page.evaluate(
                    """() => {
                    const exportBtn = Array.from(document.querySelectorAll('button'))
                      .find(b => b.textContent.includes('Xuất cụm hiện tại'));
                    const exportPanel = exportBtn.parentElement;
                    const listWrapper = exportPanel.previousElementSibling;
                    const scrollEl = listWrapper.querySelector('[style*="overflow-y"]') || listWrapper.firstElementChild;
                    scrollEl.scrollTop = scrollEl.scrollHeight;
                    const marker = Array.from(listWrapper.querySelectorAll('p'))
                      .find(el => el.textContent.includes('LAST_CLIP_MARKER'));
                    const row = marker ? marker.closest('[style*="height"]') : null;
                    return {
                      foundMarker: Boolean(marker),
                      rowBottom: row ? row.getBoundingClientRect().bottom : null,
                      wrapperBottom: listWrapper.getBoundingClientRect().bottom,
                      exportTop: exportPanel.getBoundingClientRect().top,
                    };
                }"""
                )

                assert result["foundMarker"], f"Last clip was not rendered at viewport height {vp_h}"
                assert result["rowBottom"] <= result["wrapperBottom"] + 1.0
                assert result["rowBottom"] <= result["exportTop"] + 1.0
                page.close()
            browser.close()
    finally:
        httpd.shutdown()

