import re
import scrapy
from scrapy_playwright.page import PageMethod

_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
       "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")

class EbaySpider(scrapy.Spider):
    name = "ebay"
    allowed_domains = ["ebay.com", "ebay.co.uk", "ebay.com.au", "ebay.ca", "ebay.de"]
    custom_settings = {
        "DOWNLOAD_DELAY": 3,
        "CONCURRENT_REQUESTS": 1,
        "ROBOTSTXT_OBEY": False,
        "HTTPERROR_ALLOWED_CODES": [404],
    }

    def __init__(self, url=None, urls_file=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.start_urls = []
        if url:
            self.start_urls = [url]
        elif urls_file:
            with open(urls_file, encoding="utf-8") as f:
                for line in f:
                    u = line.strip()
                    if u and "ebay.com" in u:
                        self.start_urls.append(u)
        else:
            self.start_urls = ["https://www.ebay.com/itm/134764835691"]
            self.logger.info(f"No eBay URL provided. Defaulting to sample: {self.start_urls[0]}")

    _HEADERS = {
        "User-Agent": _UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Accept-Encoding": "gzip, deflate, br",
        "Connection": "keep-alive",
        "Upgrade-Insecure-Requests": "1",
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": "none",
        "Sec-Fetch-User": "?1",
    }

    def start_requests(self):
        from urllib.parse import urlparse
        domain = "www.ebay.com"
        if self.start_urls:
            domain = urlparse(self.start_urls[0]).netloc
            
        warmup_url = f"https://{domain}/"
        # 1. Home-page warm-up to establish session cookies
        self.logger.info(f"Warming up eBay homepage to establish cookies... ({warmup_url})")
        yield scrapy.Request(
            warmup_url,
            callback=self.parse_homepage,
            headers=self._HEADERS,
            dont_filter=True,
            errback=self.errback,
        )

    def parse_homepage(self, response):
        self.logger.info("Homepage warm-up complete. Proceeding to product URLs...")
        # 2. Now request the actual product URLs
        for url in self.start_urls:
            yield scrapy.Request(
                url,
                callback=self.parse_product,
                headers=self._HEADERS,
                errback=self.errback,
            )

    def errback(self, failure):
        self.logger.error(f"Request failed: {failure.request.url} - {failure.value}")

    def parse_product(self, response):
        self.logger.info(f"Parsing eBay Listing Page: {response.url}")

        # 1. Product Title (multi-selector fallback)
        title = (response.css("h1.x-item-title__mainTitle span::text").get() or
                 response.css("h1.x-item-title__mainTitle::text").get() or
                 response.css(".vi-title-main::text").get() or
                 response.css("h1[itemprop='name']::text").get() or "").strip()

        # 2. Price & List Price
        price = (response.css(".x-price-primary span.ux-textspans::text").get() or
                 response.css("span[itemprop='price']::text").get() or
                 response.css(".x-price-primary::text").get() or
                 response.css("#prcIsum::text").get() or "").strip()
        
        list_price = response.css(".ux-textspans--STRIKETHROUGH::text").get()
        if list_price:
            price = f"{price} (List price: {list_price.strip()})"

        # 3. Item Condition
        condition = (response.css(".x-item-condition-value span.ux-textspans::text").get() or
                     response.css("[itemprop='itemCondition']::text").get() or
                     response.css(".ux-icon-text-labeled-item__text span.ux-textspans::text").get() or "New").strip()

        # 4. Product Image
        image_url = (response.css(".ux-image-filmstrip-carousel-item img::attr(src)").get() or
                     response.css(".ux-image-carousel-item img::attr(src)").get() or
                     response.css("img#icImg::attr(src)").get() or
                     response.css("div.image-gallery img::attr(src)").get() or "").strip()

        # 4b. Image Gallery
        gallery_thumbnails = (response.css("button.ux-image-grid-item img::attr(src)").getall() or 
                              response.css(".ux-image-carousel-item img::attr(src)").getall() or [])
        image_gallery = []
        for thumb in gallery_thumbnails:
            high_res = re.sub(r's-l\d+', 's-l960', thumb)
            if high_res not in image_gallery:
                image_gallery.append(high_res)

        # 5. eBay Item ID (from path or meta)
        item_id_match = re.search(r'/itm/(\d+)', response.url)
        item_id = item_id_match.group(1) if item_id_match else ""

        # 6. Seller Identity & Score
        seller_name = (response.css(".x-sellercard-atf__info__about-seller span.ux-textspans--BOLD::text").get() or
                       response.css(".x-sellercard-atf__info-about-seller a span::text").get() or
                       response.css(".mbg-nw::text").get() or
                       response.css(".seller-card a::text").get() or "").strip()

        seller_feedback_score = (response.css(".x-sellercard-atf__info__about-seller span:not(.ux-textspans--BOLD)::text").get() or "").strip()
        seller_feedback_pct = (response.css("[data-testid=x-sellercard-atf__data-store-link] span.ux-textspans--PSEUDOLINK::text").get() or
                               response.css(".x-sellercard-atf__data-store-link span.ux-textspans--PSEUDOLINK::text").get() or
                               response.css("[data-testid=x-sellercard-atf__about-seller] span.ux-textspans--PSEUDOLINK::text").get() or
                               response.css(".mbg-fb::text").get() or "").strip()
        seller_feedback = f"{seller_feedback_score} {seller_feedback_pct}".strip()

        # 7. Shipping Rates / Cost
        shipping_price = (response.css(".ux-labels-values__values-content span.ux-textspans::text").get() or
                          response.css("#fshsptxt::text").get() or
                          response.css("#shOpttps::text").get() or "Free shipping").strip()

        # 8. Listing Specifications Block (dynamically paired labels and values)
        specifications = {}
        
        # Try modern responsive specification layout first
        specs_rows = response.css(".ux-layout-section-evo__item--table-view .ux-labels-values, .ux-layout-section--itemSpecification .ux-labels-values")
        for row in specs_rows:
            label = row.css(".ux-labels-values__labels span.ux-textspans::text").get()
            val = row.css(".ux-labels-values__values span.ux-textspans::text").get()
            if label and val:
                clean_lbl = label.strip().replace(":", "")
                specifications[clean_lbl] = val.strip()

        # Try legacy attributes table fallback
        if not specifications:
            legacy_labels = response.css("td.attrLabels::text").getall()
            legacy_vals = response.css("td[width='50.0%'] span::text, td[width='50%']::text").getall()
            for l, v in zip(legacy_labels, legacy_vals):
                if l and v:
                    clean_lbl = l.strip().replace(":", "")
                    specifications[clean_lbl] = v.strip()

        # 9. Category Breadcrumbs
        category_list = (response.css("nav ul li a.seo-breadcrumb-text span::text").getall() or
                         response.css(".seo-breadcrumb-text span::text").getall() or
                         response.css(".breadcrumbs a span::text").getall() or
                         response.css("nav[aria-label='breadcrumbs'] ul li a span::text").getall() or [])
        category = " > ".join([c.strip() for c in category_list if c.strip()])

        # 10. Available Variations (Sizes, Colors, Shades, etc.)
        variations = {}
        # eBay uses different select classes depending on the page layout
        selects = response.css("select.x-msku__select-box, select.x-msku__select, select[id^='msku-opt']")
        for sel in selects:
            label = sel.attrib.get('aria-label') or sel.attrib.get('name') or "Options"
            options = sel.css("option::text").getall()
            valid_options = [o.strip() for o in options if o.strip() and "Select" not in o and "Choose" not in o]
            if valid_options:
                clean_label = label.strip().replace(":", "")
                variations[clean_label] = valid_options

        # 10b. JSON Variations (React/SSR Models)
        try:
            import json
            match = re.search(r'"MSKU"\s*:\s*(\{\s*"_type"\s*:\s*"VariationViewModel")', response.text)
            if match:
                start_idx = match.start(1)
                json_str = response.text[start_idx:]
                open_braces = 0
                end_idx = -1
                for i, char in enumerate(json_str):
                    if char == '{':
                        open_braces += 1
                    elif char == '}':
                        open_braces -= 1
                        if open_braces == 0:
                            end_idx = i + 1
                            break
                if end_idx != -1:
                    extracted = json_str[:end_idx]
                    msku_data = json.loads(extracted)
                    for menu in msku_data.get('selectMenus', []):
                        label = menu.get('displayLabel', 'Options')
                        options = []
                        for v_id in menu.get('menuItemValueIds', []):
                            val_map = msku_data.get('menuItemMap', {}).get(str(v_id), {})
                            if 'valueName' in val_map:
                                options.append(val_map['valueName'])
                        if options:
                            clean_label = label.strip().replace(":", "")
                            variations[clean_label] = options
        except Exception as e:
            self.logger.error(f"Error parsing MSKU variations: {e}")
                
        sizes = []
        colors = []
        for k, v in variations.items():
            k_lower = k.lower()
            if 'size' in k_lower:
                sizes.extend(v)
            elif 'color' in k_lower or 'colour' in k_lower or 'shade' in k_lower:
                colors.extend(v)

        yield {
            "title": title,
            "category": category,
            "price": price,
            "sizes": sizes,
            "colors": colors,
            "variations": variations,
            "condition": condition,
            "imageUrl": image_url,
            "imageGallery": image_gallery,
            "productUrl": response.url,
            "itemId": item_id,
            "sellerName": seller_name,
            "sellerFeedback": seller_feedback,
            "shippingPrice": shipping_price,
            "specifications": specifications
        }
