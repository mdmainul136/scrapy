import logging
from curl_cffi.requests import AsyncSession
from scrapy.http import HtmlResponse, Response

logger = logging.getLogger(__name__)

class CurlCffiDownloadHandler:
    def __init__(self, settings, crawler=None):
        self.settings = settings
        self.crawler = crawler

    @classmethod
    def from_crawler(cls, crawler):
        return cls(crawler.settings, crawler)

    async def download_request(self, request, spider=None):
        impersonate = request.meta.get("impersonate", "chrome124")
        
        headers = {}
        for k, v in request.headers.items():
            key = k.decode('utf-8') if isinstance(k, bytes) else k
            # Avoid sending standard Scrapy user-agents or headers that clash with curl_cffi
            if key.lower() in ("accept-encoding", "user-agent", "cookie"):
                continue
            
            headers[key] = (
                v[0].decode('utf-8') if isinstance(v, list) and isinstance(v[0], bytes)
                else (v.decode('utf-8') if isinstance(v, bytes) else v)
            )
            
        # Clean/inject cookies if present
        cookies = {}
        if request.cookies:
            cookies = (
                request.cookies
                if isinstance(request.cookies, dict)
                else dict(request.cookies)
            )
            
        method = request.method or "GET"
        
        logger.debug(f"[curl_cffi] Requesting {method} {request.url} using impersonate={impersonate}")
        
        async with AsyncSession(impersonate=impersonate) as session:
            resp = await session.request(
                method=method,
                url=request.url,
                headers=headers,
                cookies=cookies,
                data=request.body,
                timeout=30,
            )
            
            # Identify response class case-insensitively
            content_type = ""
            for k, v in resp.headers.items():
                if k.lower() == "content-type":
                    content_type = v.lower()
                    break
            
            if "html" in content_type or "xml" in content_type:
                response_cls = HtmlResponse
            else:
                response_cls = Response
                
            body = resp.content
            resp_headers = {}
            for k, v in resp.headers.items():
                if k.lower() in ("content-encoding", "content-length"):
                    continue
                resp_headers[k] = v
                
            return response_cls(
                url=resp.url,
                status=resp.status_code,
                headers=resp_headers,
                body=body,
                encoding="utf-8",
                request=request,
            )
