"""
Amazon Best Sellers Spider
Uses scrapy-playwright (real Chromium) to bypass anti-bot challenges and parse grid items.

Run:
    scrapy crawl amazon_bestsellers -a url="https://www.amazon.com/Best-Sellers-Electronics/zgbs/electronics" -o output/bestsellers.json
"""

import re
import scrapy
from scrapy_playwright.page import PageMethod

_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
       "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")


class AmazonBestsellersSpider(scrapy.Spider):
    name = "amazon_bestsellers"
    allowed_domains = ["amazon.com"]
    custom_settings = {
        "DOWNLOAD_DELAY": 3,
        "CONCURRENT_REQUESTS": 1,
        "ROBOTSTXT_OBEY": False,
    }

    def __init__(self, url=None, max_pages=2, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.max_pages = int(max_pages)
        if url:
            self.start_url = url
        else:
            self.start_url = "https://www.amazon.com/Best-Sellers-Electronics/zgbs/electronics"
            self.logger.info(f"Defaulting to Electronics Best Sellers: {self.start_url}")

    def start_requests(self):
        yield scrapy.Request(
            self.start_url,
            callback=self.parse_bestsellers_page,
            meta={
                "page_number": 1,
                "playwright": True,
                "playwright_include_page": True,
                "playwright_page_methods": [
                    # Wait until the Best Seller grid container renders fully
                    PageMethod("wait_for_selector", "div#gridItemRoot, .zg-grid-general-wrapper", timeout=25000),
                    # Incremental scroll loop (6 steps of 800px) to trigger dynamic and lazy price loaders
                    PageMethod("evaluate", "window.scrollBy(0, 800)"),
                    PageMethod("wait_for_timeout", 1500),
                    PageMethod("evaluate", "window.scrollBy(0, 800)"),
                    PageMethod("wait_for_timeout", 1500),
                    PageMethod("evaluate", "window.scrollBy(0, 800)"),
                    PageMethod("wait_for_timeout", 1500),
                    PageMethod("evaluate", "window.scrollBy(0, 800)"),
                    PageMethod("wait_for_timeout", 1500),
                    PageMethod("evaluate", "window.scrollBy(0, 800)"),
                    PageMethod("wait_for_timeout", 1500),
                    PageMethod("evaluate", "window.scrollBy(0, 800)"),
                    PageMethod("wait_for_timeout", 1500),
                ],
                "playwright_context_kwargs": {"user_agent": _UA},
            },
            errback=self.errback,
        )

    def errback(self, failure):
        self.logger.error(f"Request failed: {failure.request.url} - {failure.value}")

    async def parse_bestsellers_page(self, response):
        page = response.meta["playwright_page"]
        await page.close()

        current_page = response.meta.get("page_number", 1)
        items = response.css("div#gridItemRoot, .zg-grid-general-wrapper .a-cardui, div[id^='gridItemRoot']")
        self.logger.info(f"PAGE {current_page}: FOUND {len(items)} BEST SELLER PRODUCTS!")

        for item in items:
            # 1. Rank
            rank = (item.css("span.zg-bdg-text::text").get("") or 
                    item.css("span.zg-badge-text::text").get("") or 
                    item.css(".zg-badge-text::text").get("")).strip()
            rank_clean = rank.replace("#", "").strip()

            # 2. Title
            title = (item.css("a.a-link-normal[role='link'] span div::text").get() or
                     item.css("div.p13n-sc-css-line-clamp-2::text").get() or
                     item.css("div.p13n-sc-truncate-desktop-type2::text").get() or
                     item.css(".p13n-sc-css-line-clamp-3::text").get() or
                     item.css("span.a-size-small.a-color-base::text").get() or "").strip()

            # 3. Product URL
            raw_url = (item.css("a.a-link-normal[role='link']::attr(href)").get() or
                       item.css("a.a-link-normal::attr(href)").get() or "")
            product_url = response.urljoin(raw_url) if raw_url else ""

            # 4. ASIN extraction
            asin_match = re.search(r'/(?:dp|gp/product)/([A-Z0-9]{10})', product_url)
            asin = asin_match.group(1) if asin_match else ""

            # 5. Price (Cascading fallback to catch promotions, standard catalog and multi-offers)
            price = item.css("span.p13n-sc-price::text").get()
            if not price:
                price = item.css("span.a-color-price::text").get()
            if not price:
                price = item.css("span.a-price span.a-offscreen::text").get()
            if not price:
                price = item.css(".a-size-base.a-color-price::text").get()
            if not price:
                # Fallback to search links for dollar amounts (e.g. "offers from $XX.XX")
                link_texts = item.css("a.a-link-normal::text").getall()
                for txt in link_texts:
                    txt_strip = txt.strip()
                    if "$" in txt_strip:
                        price = txt_strip
                        break
            if not price:
                # Final generic span tag check
                span_texts = item.css("span::text").getall()
                for txt in span_texts:
                    txt_strip = txt.strip()
                    if txt_strip.startswith("$"):
                        price = txt_strip
                        break
            
            price = (price or "").strip().replace("\n", "")

            # 6. Rating (Star Rating)
            rating_str = item.css("a[href*='/product-reviews/']::attr(aria-label)").get("") or ""
            rating_match = re.search(r'([0-9.]+)\s+out\s+of\s+5', rating_str)
            rating = rating_match.group(1) if rating_match else ""
            if not rating:
                rating_alt = item.css("i.a-icon-star span.a-icon-alt::text").get("")
                if rating_alt:
                    rating = rating_alt.split(" ")[0].strip()

            # 7. Reviews Count
            reviews_count = (item.css("a[href*='/product-reviews/'] span::text").get("") or
                             item.css("a[href*='/product-reviews/'] span.a-size-small::text").get("") or
                             item.css("span.a-size-small.a-color-secondary::text").get("")).strip()
            # Clean non-digit characters (e.g. commas)
            reviews_count_clean = "".join(filter(str.isdigit, reviews_count))
            reviews_count_int = int(reviews_count_clean) if reviews_count_clean else 0

            # Only yield items that have at least a rank or title to prevent empty lines
            if rank_clean or title:
                yield {
                    "rank": int(rank_clean) if rank_clean.isdigit() else rank_clean,
                    "title": title,
                    "url": product_url,
                    "asin": asin,
                    "price": price,
                    "rating": float(rating) if rating else None,
                    "reviewsCount": reviews_count_int
                }

        # --- Pagination Block (go to next page if available and under max_pages limit) ---
        if current_page < self.max_pages:
            next_page = (response.css("ul.a-pagination li.a-last a::attr(href)").get() or
                         response.css("li.a-last a::attr(href)").get())
            if next_page:
                next_url = response.urljoin(next_page)
                self.logger.info(f"Navigating to Next Page ({current_page + 1}/{self.max_pages}): {next_url}")
                yield scrapy.Request(
                    next_url,
                    callback=self.parse_bestsellers_page,
                    meta={
                        "page_number": current_page + 1,
                        "playwright": True,
                        "playwright_include_page": True,
                        "playwright_page_methods": [
                            PageMethod("wait_for_selector", "div#gridItemRoot, .zg-grid-general-wrapper", timeout=25000),
                            PageMethod("evaluate", "window.scrollBy(0, 800)"),
                            PageMethod("wait_for_timeout", 1500),
                            PageMethod("evaluate", "window.scrollBy(0, 800)"),
                            PageMethod("wait_for_timeout", 1500),
                            PageMethod("evaluate", "window.scrollBy(0, 800)"),
                            PageMethod("wait_for_timeout", 1500),
                            PageMethod("evaluate", "window.scrollBy(0, 800)"),
                            PageMethod("wait_for_timeout", 1500),
                            PageMethod("evaluate", "window.scrollBy(0, 800)"),
                            PageMethod("wait_for_timeout", 1500),
                            PageMethod("evaluate", "window.scrollBy(0, 800)"),
                            PageMethod("wait_for_timeout", 1500),
                        ],
                        "playwright_context_kwargs": {"user_agent": _UA},
                    },
                    errback=self.errback,
                )
