import asyncio
import sys
import tempfile
import threading
from pathlib import Path


def _new_loop() -> asyncio.AbstractEventLoop:
    if sys.platform == "win32":
        return asyncio.ProactorEventLoop()
    return asyncio.new_event_loop()


class BrowserSession:
    def __enter__(self):
        self._loop = _new_loop()
        self._thread = threading.Thread(target=self._loop.run_forever, daemon=True)
        self._thread.start()
        self._tmp = tempfile.TemporaryDirectory()
        self._counter = 0
        try:
            self._call(self._start())
        except BaseException:
            self._shutdown_loop()
            raise
        return self

    def __exit__(self, *exc):
        try:
            self._call(self._stop())
        finally:
            self._shutdown_loop()

    def _shutdown_loop(self):
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join(timeout=10)
        self._loop.close()
        self._tmp.cleanup()

    def _call(self, coro):
        return asyncio.run_coroutine_threadsafe(coro, self._loop).result()

    async def _start(self):
        from playwright.async_api import async_playwright

        self._pw = await async_playwright().start()
        self._browser = await self._pw.chromium.launch()

    async def _stop(self):
        await self._browser.close()
        await self._pw.stop()

    def _write(self, html_text: str) -> Path:
        self._counter += 1
        path = Path(self._tmp.name) / f"page{self._counter}.html"
        path.write_text(html_text, encoding="utf-8")
        return path

    async def _open(self, html_text: str, viewport: tuple[int, int], scale: float, script: str | None):
        page = await self._browser.new_page(viewport={"width": viewport[0], "height": viewport[1]}, device_scale_factor=scale)
        await page.goto(self._write(html_text).as_uri())
        await page.evaluate("document.fonts.ready")
        if script:
            await page.evaluate(script)
        return page

    async def _pdf(self, html_text, viewport, script, pdf_options):
        page = await self._open(html_text, viewport, 1.0, script)
        try:
            return await page.pdf(**pdf_options)
        finally:
            await page.close()

    async def _png(self, html_text, viewport, scale, script, full_page):
        from playwright.async_api import Error as PlaywrightError

        for attempt in range(3):
            page = await self._open(html_text, viewport, scale, script)
            try:
                return await page.screenshot(full_page=full_page)
            except PlaywrightError:
                if attempt == 2:
                    raise
            finally:
                await page.close()

    def pdf(self, html_text: str, viewport: tuple[int, int], script: str | None = None, **pdf_options) -> bytes:
        return self._call(self._pdf(html_text, viewport, script, pdf_options))

    def png(self, html_text: str, viewport: tuple[int, int], scale: float = 1.0, script: str | None = None,
            full_page: bool = False) -> bytes:
        return self._call(self._png(html_text, viewport, scale, script, full_page))
