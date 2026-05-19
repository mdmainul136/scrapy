import json
import scrapy

_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
       "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")

class WalmartSearchSpider(scrapy.Spider):
    name = "walmart_search"
    allowed_domains = ["walmart.com"]
    custom_settings = {
        "DOWNLOAD_DELAY": 3,
        "CONCURRENT_REQUESTS": 1,
        "ROBOTSTXT_OBEY": False,
        "HTTPERROR_ALLOWED_CODES": [404],
    }

    def __init__(self, url=None, query=None, cookies=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Parse raw cookie string copied from browser DevTools
        self.extra_cookies = {}
        if cookies:
            for part in cookies.split(";"):
                part = part.strip()
                if "=" in part:
                    k, v = part.split("=", 1)
                    self.extra_cookies[k.strip()] = v.strip()
            self.logger.info(f"Browser cookies loaded: {len(self.extra_cookies)} cookie(s) injected.")
        if url:
            self.start_url = url
        elif query:
            clean_query = query.replace(" ", "+")
            self.start_url = f"https://www.walmart.com/search?q={clean_query}"
        else:
            self.start_url = "https://www.walmart.com/search?q=lipstick"
            self.logger.info(f"No URL/Query provided. Defaulting to: {self.start_url}")

    def start_requests(self):
        # Always warm up via home page first to build natural session cookies
        yield scrapy.Request(
            "https://www.walmart.com/",
            callback=self._after_home_warmup,
            meta={
                "playwright": True,
                "playwright_include_page": True,
                "playwright_context_kwargs": {"user_agent": _UA},
                "extra_cookies": self.extra_cookies,
            },
            errback=self.errback,
        )

    async def _after_home_warmup(self, response):
        """Step 1: Home page loaded. Inject cookies then navigate to search URL."""
        page = response.meta["playwright_page"]
        extra_cookies = response.meta.get("extra_cookies", {})
        try:
            # Inject any real browser cookies the user provided
            if extra_cookies:
                self.logger.info(f"Injecting {len(extra_cookies)} real browser cookies into Playwright context...")
                cookie_list = [{"name": k, "value": v, "domain": ".walmart.com", "path": "/"}
                               for k, v in extra_cookies.items()]
                await page.context.add_cookies(cookie_list)

            self.logger.info("Home page warm-up complete. Now navigating to search URL...")
            await page.wait_for_timeout(2000)
            await page.goto(self.start_url, wait_until="load", timeout=35000)
            await page.wait_for_timeout(2000)

            # Check for block page
            current_url = page.url
            if "blocked" in current_url or "captcha" in current_url.lower():
                self.logger.error(
                    "\n" + "="*60 +
                    "\nSTILL BLOCKED by Walmart PerimeterX!\n"
                    "OPTIONS:\n"
                    "  1. Run with ScraperAPI: -a scraperapi_key=YOUR_KEY\n"
                    "  2. Copy cookies from your browser and pass -a cookies=\"...\""
                    "\n" + "="*60
                )
                await page.close()
                return

            html_content = await page.content()
            selector = scrapy.Selector(text=html_content)
        finally:
            await page.close()

        self.logger.info("Parsing Walmart search page after warm-up...")
        for item in self._extract_products(selector, response):
            yield item

    def errback(self, failure):
        self.logger.error(f"Request failed: {failure.request.url} - {failure.value}")


    def _extract_products(self, selector, response):
        """Shared product extraction logic used by both Playwright and ScraperAPI modes."""
        # 1. Extract Next.js script payload
        script_content = selector.xpath('//script[@id="__NEXT_DATA__"]/text()').get()
        if not script_content:
            self.logger.error(f"Could not locate __NEXT_DATA__ script tag on page: {response.url}")
            return

        try:
            raw_data = json.loads(script_content)
        except Exception as e:
            self.logger.error(f"Failed to decode __NEXT_DATA__ JSON: {e}")
            return

        # 2. Recursively find all product card nodes
        products = self.find_products_recursively(raw_data)
        self.logger.info(f"Recursively identified {len(products)} product cards in NextJS JSON payload!")

        for rank, p in enumerate(products, 1):
            name = str(p.get("name") or "").strip()
            us_item_id = p.get("usItemId") or p.get("id") or p.get("itemId")
            
            # Extract price dynamically from structured formats
            price = ""
            price_info = p.get("priceInfo") or {}
            current_price = price_info.get("currentPrice") or {}
            
            price_val = current_price.get("price")
            if price_val is not None:
                price = f"${price_val}" if not str(price_val).startswith("$") else str(price_val)
            else:
                raw_price = current_price.get("priceString") or p.get("price") or ""
                if raw_price is not None:
                    price_str = str(raw_price).strip()
                    if price_str and not price_str.startswith("$") and not price_str.isalpha():
                        price = f"${price_str}"
                    else:
                        price = price_str
                else:
                    price = ""

            # Extract canonical absolute URL
            canonical_url = p.get("canonicalUrl") or ""
            product_url = response.urljoin(canonical_url) if canonical_url else ""

            # Image
            image_info = p.get("imageInfo") or {}
            image_url = image_info.get("primaryImageUrl") or p.get("imageUrl") or p.get("image") or ""

            # Rating
            rating_node = p.get("rating") or {}
            rating = rating_node.get("averageRating") or p.get("averageRating") or ""
            reviews_count = rating_node.get("numberOfReviews") or p.get("numberOfReviews") or 0

            # Brand & Seller
            brand = p.get("brand") or p.get("brandName") or ""
            if isinstance(brand, list):
                brand = ", ".join(brand)
            seller = p.get("sellerName") or "Walmart.com"

            # Stock availability
            availability = (p.get("availabilityStatus") or "").upper()
            in_stock = availability == "IN_STOCK" or "IN STOCK" in (p.get("availabilityStatusDisplay") or "").upper()

            yield {
                "rank": rank,
                "name": name,
                "usItemId": str(us_item_id) if us_item_id else "",
                "price": str(price).strip(),
                "productUrl": product_url,
                "imageUrl": image_url,
                "rating": float(rating) if rating else None,
                "reviewsCount": int(reviews_count) if reviews_count else 0,
                "brandName": brand,
                "sellerName": seller,
                "inStock": in_stock
            }

    def find_products_recursively(self, data):
        products = []
        seen_ids = set()

        def recurse(node):
            if isinstance(node, dict):
                # Signature of a valid search product item: contains canonicalUrl, name, and an identifier
                if "canonicalUrl" in node and "name" in node and ("usItemId" in node or "id" in node or "itemId" in node):
                    item_id = node.get("usItemId") or node.get("id") or node.get("itemId")
                    # Exclude parent wrappers or non-product dictionaries by confirming they represent display items
                    if item_id and item_id not in seen_ids and "/ip/" in str(node.get("canonicalUrl")):
                        products.append(node)
                        seen_ids.add(item_id)
                        return
                for k, v in node.items():
                    recurse(v)
            elif isinstance(node, list):
                for sub in node:
                    recurse(sub)

        recurse(data)
        return products
