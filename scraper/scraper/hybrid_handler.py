import logging
from scrapy_playwright.handler import ScrapyPlaywrightDownloadHandler
from scraper.curl_handler import CurlCffiDownloadHandler

logger = logging.getLogger(__name__)

class HybridDownloadHandler:
    lazy = False  # Eager loading so engine_started signals are received

    def __init__(self, settings, crawler=None):
        self.settings = settings
        self.crawler = crawler
        # ScrapyPlaywrightDownloadHandler only accepts a single argument: crawler
        self.playwright_handler = ScrapyPlaywrightDownloadHandler(crawler)
        self.curl_handler = CurlCffiDownloadHandler(settings, crawler)

    @classmethod
    def from_crawler(cls, crawler):
        return cls(crawler.settings, crawler)

    async def open_spider(self, spider):
        if hasattr(self.playwright_handler, "open_spider"):
            import inspect
            res = self.playwright_handler.open_spider(spider)
            if inspect.isawaitable(res):
                await res
        if hasattr(self.curl_handler, "open_spider"):
            import inspect
            res = self.curl_handler.open_spider(spider)
            if inspect.isawaitable(res):
                await res

    async def close(self):
        if hasattr(self.playwright_handler, "close"):
            import inspect
            res = self.playwright_handler.close()
            if inspect.isawaitable(res):
                await res
        if hasattr(self.curl_handler, "close"):
            import inspect
            res = self.curl_handler.close()
            if inspect.isawaitable(res):
                await res

    async def download_request(self, request, spider=None):
        if spider is None:
            spider = self.crawler.spider if self.crawler else None
        if request.meta.get("playwright"):
            logger.debug(f"[HybridHandler] Routing to Playwright: {request.url}")
            import inspect
            sig = inspect.signature(self.playwright_handler.download_request)
            if len(sig.parameters) >= 2:
                return await self.playwright_handler.download_request(request, spider)
            else:
                return await self.playwright_handler.download_request(request)
        else:
            logger.debug(f"[HybridHandler] Routing to curl_cffi: {request.url}")
            return await self.curl_handler.download_request(request, spider)
