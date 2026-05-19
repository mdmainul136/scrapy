import scrapy
from scrapy_playwright.page import PageMethod

_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
       "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")

class GoogleSpider(scrapy.Spider):
    name = "google"
    allowed_domains = ["google.com"]
    custom_settings = {
        "DOWNLOAD_DELAY": 3,
        "CONCURRENT_REQUESTS": 1,
        "ROBOTSTXT_OBEY": False,
        "HTTPERROR_ALLOWED_CODES": [404],
    }

    def __init__(self, mode="search", query=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.mode = mode.lower()
        self.query = query or "scraping solutions"
        clean_query = self.query.replace(" ", "+")

        if self.mode == "search":
            self.start_url = f"https://www.google.com/search?q={clean_query}&num=20"
        elif self.mode == "shopping":
            self.start_url = f"https://www.google.com/search?q={clean_query}&tbm=shop"
        elif self.mode == "news":
            self.start_url = f"https://www.google.com/search?q={clean_query}&tbm=nws"
        elif self.mode == "jobs":
            self.start_url = f"https://www.google.com/search?q={clean_query}&ibp=htl;jobs"
        elif self.mode == "maps":
            self.start_url = f"https://www.google.com/maps/search/{clean_query}"
        else:
            self.start_url = f"https://www.google.com/search?q={clean_query}"
            self.logger.warning(f"Unknown mode '{self.mode}', defaulting to organic Search.")

    def start_requests(self):
        # Determine wait selector based on vertical mode
        wait_selector = "div.g, h3"  # Default organic Search
        if self.mode == "shopping":
            wait_selector = "div.sh-dgr__grid-result, div.g, .sh-pr__product-results-grid, div.sh-np__click-target"
        elif self.mode == "news":
            wait_selector = "div.SoAPbb, div.g, a.WlyZ2f, div.n0wR6d"
        elif self.mode == "jobs":
            wait_selector = "li.iP314c, [data-job-id], .TL8R3c, div[role='heading']"
        elif self.mode == "maps":
            wait_selector = "div.Nv2F6c, a.hfpxzc, div[role='feed']"

        yield scrapy.Request(
            self.start_url,
            callback=self.parse_google,
            meta={
                "playwright": True,
                "playwright_include_page": True,
                "playwright_page_methods": [
                    PageMethod("wait_for_selector", wait_selector, timeout=25000),
                    PageMethod("evaluate", "window.scrollBy(0, 1000)"),
                    PageMethod("wait_for_timeout", 1500),
                ],
                "playwright_context_kwargs": {"user_agent": _UA},
            },
            errback=self.errback,
        )

    def errback(self, failure):
        self.logger.error(f"Request failed: {failure.request.url} - {failure.value}")

    async def parse_google(self, response):
        page = response.meta["playwright_page"]
        await page.close()

        self.logger.info(f"Parsing Google Ecosystem [MODE={self.mode}] for query: '{self.query}'")
        if self.mode == "search":
            for item in self.parse_organic_search(response):
                yield item
        elif self.mode == "shopping":
            for item in self.parse_shopping(response):
                yield item
        elif self.mode == "news":
            for item in self.parse_news(response):
                yield item
        elif self.mode == "jobs":
            for item in self.parse_jobs(response):
                yield item
        elif self.mode == "maps":
            for item in self.parse_maps(response):
                yield item
        else:
            for item in self.parse_organic_search(response):
                yield item

    def parse_organic_search(self, response):
        # Semantic structural traversal centered on h3 search result titles
        h3s = response.css("h3")
        rank = 1
        for h3 in h3s:
            title = "".join(h3.css("::text").getall()).strip()
            if not title or "Featured snippet" in title or "People also ask" in title:
                continue

            # Traverse structurally to locate direct organic link
            link = h3.xpath("./ancestor::a[1]/@href").get()
            if not link:
                link = h3.css("a::attr(href)").get() or h3.xpath("./following-sibling::a[1]/@href").get()
            if not link:
                link = h3.xpath("../ancestor::a[1]/@href").get()
            if not link:
                link = h3.xpath("parent::a/@href").get() or h3.xpath("ancestor::a/@href").get()

            if not link or not link.startswith("http") or "google.com" in link:
                continue

            # Extract snippet description from ancestor container
            description = ""
            parent_container = h3.xpath("./ancestor::div[contains(@class, 'g') or contains(@class, 'tF2Cxc') or contains(@class, 'MjjYud') or contains(@class, 'yuRUbf')][1]")
            if parent_container:
                description = "".join(parent_container.css(".VwiC3b::text, .VwiC3b span::text, .yD75Nd::text, [style*='-webkit-line-clamp']::text, .yBFn2d::text").getall()).strip()
                if not description:
                    description = "".join(parent_container.xpath(".//div[contains(@class, 'kb0PBd') or contains(@class, 'wdOq6c') or contains(@class, 'VwiC3b') or contains(@class, 'yD75Nd')]//text()").getall()).strip()

            yield {
                "rank": rank,
                "title": title,
                "url": link,
                "description": description
            }
            rank += 1

    def parse_shopping(self, response):
        items = response.css("div.sh-dgr__grid-result, div.g, .sh-pr__product-results-grid > div, div.sh-np__click-target")
        rank = 1
        for item in items:
            title = (item.css("h3::text").get() or 
                     item.css(".X1nyJ::text").get() or 
                     item.css(".sh-np__product-title::text").get() or "").strip()
            price = (item.css(".a8Pemb::text").get() or 
                     item.css(".sh-pr__price span::text").get() or 
                     item.css(".price span::text").get() or "").strip()
            seller = (item.css(".aULbKc::text").get() or 
                      item.css(".sh-np__seller-container::text").get() or 
                      item.css(".sh-dgr__seller-link::text").get() or 
                      item.css(".IuHnof::text").get() or "").strip()
            rating = (item.css("span.Rqd43b::text").get() or 
                      item.css("span[aria-label*='stars']::attr(aria-label)").get() or "").strip()
            url = (item.css("a[href*='/shopping/product/']::attr(href)").get() or 
                   item.css("a.Lq5e9e::attr(href)").get() or 
                   item.css("a.sh-dgr__thumbnail::attr(href)").get() or "").strip()

            if title:
                yield {
                    "rank": rank,
                    "title": title,
                    "price": price,
                    "seller": seller,
                    "rating": rating,
                    "url": response.urljoin(url) if url else ""
                }
                rank += 1

    def parse_news(self, response):
        items = response.css("div.SoAPbb, div.g, a.WlyZ2f, div.n0wR6d")
        rank = 1
        for item in items:
            title = (item.css("div[role='heading']::text").get() or 
                     item.css("h3::text").get() or 
                     item.css(".mCBKyc::text").get() or "").strip()
            publisher = (item.css(".Mg5Zeb::text").get() or 
                         item.css(".WF5fGe::text").get() or 
                         item.css(".nDgy9d::text").get() or "").strip()
            age = (item.css(".OSrXXb::text").get() or 
                   item.css(".LfSJme::text").get() or 
                   item.css(".h13r5e span::text").get() or "").strip()
            link = (item.css("a::attr(href)").get() or "").strip()

            if title and link:
                yield {
                    "rank": rank,
                    "title": title,
                    "publisher": publisher,
                    "publishedTime": age,
                    "url": response.urljoin(link)
                }
                rank += 1

    def parse_jobs(self, response):
        items = response.css("li.iP314c, [data-job-id], .TL8R3c")
        rank = 1
        for item in items:
            title = (item.css(".Bj2VSb::text").get() or 
                     item.css(".KLsYfe::text").get() or 
                     item.css("div.rcb5pf div.vTvOGe::text").get() or 
                     item.css(".tM2tAc::text").get() or "").strip()
            company = (item.css(".v17xee::text").get() or 
                       item.css(".FCUp0c::text").get() or 
                       item.css(".sNnlc::text").get() or "").strip()
            location = (item.css(".Q8Z4Zd::text").get() or 
                        item.css(".rSldw::text").get() or 
                        item.css(".HE33re::text").get() or "").strip()
            description = (item.css(".yN12yc::text").get() or 
                           item.css(".HB1aHc::text").get() or "").strip()

            if title:
                yield {
                    "rank": rank,
                    "title": title,
                    "company": company,
                    "location": location,
                    "snippet": description
                }
                rank += 1

    def parse_maps(self, response):
        items = response.css("div.Nv2F6c, a.hfpxzc, div[role='feed'] > div")
        rank = 1
        for item in items:
            name = (item.css("a.hfpxzc::attr(aria-label)").get() or 
                    item.css(".qBF1Pd::text").get() or "").strip()
            url = (item.css("a.hfpxzc::attr(href)").get() or "").strip()
            rating = (item.css("span.MW4etd::text").get() or 
                      item.css("span.fontBodyMedium span[aria-label*='stars']::attr(aria-label)").get() or "").strip()
            details = (item.css("span.W4P4ne::text").get() or 
                       item.css(".UY7F9::text").get() or "").strip()

            if name:
                yield {
                    "rank": rank,
                    "name": name,
                    "rating": rating,
                    "details": details,
                    "url": url
                }
                rank += 1
