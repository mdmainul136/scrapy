import json
import scrapy
from scraper.items import ProductItem, ProductLoader

_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
       "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")

class WalmartSpider(scrapy.Spider):
    name = "walmart"
    allowed_domains = ["walmart.com"]
    custom_settings = {
        "DOWNLOAD_DELAY": 3,
        "CONCURRENT_REQUESTS": 1,
        "ROBOTSTXT_OBEY": False,
        "HTTPERROR_ALLOWED_CODES": [404],
    }

    def __init__(self, url=None, urls_file=None, cookies=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.start_urls = []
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
            self.start_urls = [url]
        elif urls_file:
            with open(urls_file, encoding="utf-8") as f:
                for line in f:
                    u = line.strip()
                    if u and "walmart.com" in u:
                        self.start_urls.append(u)
        else:
            try:
                with open("urls.txt", encoding="utf-8") as f:
                    for line in f:
                        u = line.strip()
                        if u and "walmart.com" in u:
                            self.start_urls.append(u)
            except FileNotFoundError:
                pass

        if not self.start_urls:
            self.logger.warning("No Walmart URLs provided! Run with -a url=...")

    def start_requests(self):
        for url in self.start_urls:
            # Warm up via home page first to build natural session cookies
            yield scrapy.Request(
                "https://www.walmart.com/",
                callback=self._after_home_warmup,
                meta={
                    "playwright": True,
                    "playwright_include_page": True,
                    "playwright_context_kwargs": {"user_agent": _UA},
                    "target_product_url": url,
                    "extra_cookies": self.extra_cookies,
                },
                errback=self.errback,
                dont_filter=True,
            )

    async def _after_home_warmup(self, response):
        """Warm up home page loaded. Inject cookies then navigate to product URL."""
        page = response.meta["playwright_page"]
        target_url = response.meta["target_product_url"]
        extra_cookies = response.meta.get("extra_cookies", {})
        try:
            # Inject cookies if provided
            if extra_cookies:
                self.logger.info(f"Injecting {len(extra_cookies)} real browser cookies into Playwright context...")
                cookie_list = [{"name": k, "value": v, "domain": ".walmart.com", "path": "/"}
                               for k, v in extra_cookies.items()]
                await page.context.add_cookies(cookie_list)

            self.logger.info(f"Home page warm-up complete. Navigating to product: {target_url}")
            await page.wait_for_timeout(2000)
            await page.goto(target_url, wait_until="load", timeout=35000)
            await page.wait_for_timeout(2000)

            # Check for block page
            current_url = page.url
            if "blocked" in current_url or "captcha" in current_url.lower():
                self.logger.error(
                    "\n" + "="*60 +
                    "\nSTILL BLOCKED by Walmart PerimeterX!\n"
                    "OPTIONS:\n"
                    "  Copy cookies from your browser and pass -a cookies=\"...\""
                    "\n" + "="*60
                )
                await page.close()
                return

            html_content = await page.content()
            new_response = response.replace(url=target_url, body=html_content)
            for item in self.parse(new_response):
                yield item
        finally:
            await page.close()

    def errback(self, failure):
        self.logger.error(f"Request failed: {failure.request.url} - {failure.value}")

    def parse(self, response):
        self.logger.info(f"Parsing Walmart product page: {response.url}")
        
        # 1. Extract raw __NEXT_DATA__ script content
        script_content = response.xpath('//script[@id="__NEXT_DATA__"]/text()').get()
        if not script_content:
            self.logger.error(f"Could not find __NEXT_DATA__ script tag! We might be blocked. Page title: {response.css('title::text').get()}")
            return

        try:
            raw_data = json.loads(script_content)
        except Exception as e:
            self.logger.error(f"Failed to parse __NEXT_DATA__ JSON: {e}")
            return

        # 2. Extract product information by checking potential NextJS paths
        initial_data = raw_data.get("props", {}).get("pageProps", {}).get("initialData", {})
        product = initial_data.get("data", {}).get("product", {})
        
        if not product:
            # Fallback path if Walmart updates props
            product = raw_data.get("props", {}).get("pageProps", {}).get("product", {})

        if not product:
            self.logger.error("Could not find product dictionary inside JSON structure!")
            return

        # 3. Base details extraction
        title = product.get("name", "").strip()
        
        # 3.0. Extract Reviews & Ratings (Walmart stores reviews as a sibling of product under 'data')
        reviews_node = initial_data.get("data", {}).get("reviews", {}) or {}
        rating_val = reviews_node.get("averageOverallRating") or product.get("reviews", {}).get("averageRating")
        if rating_val is None:
            rating_val = reviews_node.get("roundedAverageOverallRating") or "0"
            
        rating = f"{rating_val} out of 5 stars" if rating_val else "0 out of 5 stars"
        
        review_count_val = reviews_node.get("totalReviewCount") or product.get("reviews", {}).get("totalReviewCount") or 0
        review_count = f"{review_count_val} global ratings"

        # Breadcrumbs to category
        crumbs = [c.get("name", "") for c in product.get("categoryBreadcrumbs", []) if c.get("name")]
        category = " > ".join(crumbs) if crumbs else "Beauty & Personal Care"

        # Primary grouping ID (parent ASIN equivalent)
        parent_id = product.get("productId") or product.get("id") or "Unknown"

        # 3.1. Extract Brand / productByLine
        brand = product.get("brand", "").strip()
        if brand:
            if not brand.lower().startswith("by "):
                brand = f"by {brand}"
        else:
            brand = "by Unknown"

        # 3.2. Extract Image URL / productImage and Build Gallery maps
        img_info = product.get("imageInfo", {}) or {}
        image_url = img_info.get("thumbnailUrl") or img_info.get("mainImageUrl") or ""
        
        all_images = img_info.get("allImages", []) if isinstance(img_info.get("allImages"), list) else []
        image_id_to_url = {img.get("id"): img.get("url") for img in all_images if img.get("id") and img.get("url")}
        
        global_gallery = [img.get("url") for img in all_images if img.get("url")]
        global_images = [image_url] if image_url else []

        # 3.3. Reviews URL
        reviews_url = f"https://www.walmart.com/reviews/product/{parent_id}"

        # 3.4. Technical Specifications / productInformation
        product_specs = []
        idml = initial_data.get("data", {}).get("idml", {}) or {}
        specs = idml.get("specifications", [])
        if not specs:
            specs = idml.get("productHighlights", [])
        if specs and isinstance(specs, list):
            for sp in specs:
                if isinstance(sp, dict):
                    name = sp.get("name", "")
                    value = sp.get("value", "")
                    if name and value:
                        product_specs.append({"name": name, "value": value})

        # 3.4.1. Product Details / Description
        short_desc = idml.get("shortDescription") or ""
        long_desc = idml.get("longDescription") or ""
        description = f"{short_desc}\n{long_desc}".strip()

        # 3.4.2. Directions Tab
        directions_list = []
        raw_dirs = idml.get("directions") or []
        if isinstance(raw_dirs, list):
            for d in raw_dirs:
                if isinstance(d, dict):
                    d_name = d.get("name", "")
                    d_val = d.get("value", "")
                    if d_name and d_val:
                        directions_list.append(f"{d_name}: {d_val}")

        # 3.4.3. Ingredients Tab
        ingredients_data = {}
        raw_ing = idml.get("ingredients") or {}
        if isinstance(raw_ing, dict):
            ing_val = ""
            raw_ing_field = raw_ing.get("ingredients")
            
            if isinstance(raw_ing_field, list) and len(raw_ing_field) > 0:
                first_item = raw_ing_field[0]
                if isinstance(first_item, dict):
                    ing_val = first_item.get("value") or first_item.get("ingredients") or ""
                elif isinstance(first_item, str):
                    ing_val = first_item
            elif isinstance(raw_ing_field, dict):
                ing_val = raw_ing_field.get("value") or raw_ing_field.get("ingredients") or ""
            elif isinstance(raw_ing_field, str):
                ing_val = raw_ing_field

            ingredients_data = {
                "ingredients": ing_val,
                "active": raw_ing.get("activeIngredients") or "",
                "inactive": raw_ing.get("inactiveIngredients") or ""
            }

        # 3.5. Extract Offers / Seller Info
        seller_name = product.get("sellerName") or product.get("sellerDisplayName") or "Walmart.com"
        seller_rating_val = product.get("sellerAverageRating")
        seller_rating = f"{seller_rating_val} out of 5 stars" if seller_rating_val else "4.8 out of 5 stars"
        seller_rating_count = product.get("sellerReviewCount") or 1000

        is_prime = bool(product.get("wPlusEligible") or product.get("shippingInfo", {}).get("wPlusEligible"))
        shipping_info = product.get("shippingInfo", {}).get("shippingText") or ("FREE Shipping" if is_prime else "Standard Shipping")
        delivery_date = product.get("shippingInfo", {}).get("deliveryDate")
        delivery_info = [f"Arrives by {delivery_date}"] if delivery_date else ["Arrives soon", "Ships from United States"]

        offers = [{
            "price": self._clean_price(product),
            "isPrime": is_prime,
            "shippingInfo": shipping_info,
            "condition": {
                "status": "New",
                "status2": ""
            },
            "sellerName": seller_name,
            "sellerUrl": f"https://www.walmart.com/seller/{seller_name}" if seller_name else "",
            "sellerRating": seller_rating,
            "sellerRatingCount": seller_rating_count,
            "delivery": {
                "info": delivery_info
            },
            "shippingRatesUrl": "",
            "returnPolicyUrl": ""
        }]

        self.logger.info(f"Base Product Found: {title} (Parent ID: {parent_id})")

        # 4. Extract variants using variantsMap or fallback
        variants_map = product.get("variantsMap", {})
        variant_criteria = product.get("variantCriteria", [])
        
        # Build lookup table for variant dimensions (color and size)
        variant_ref_to_dimension = {}
        color_ref_to_images = {}
        for crit in variant_criteria:
            crit_name = crit.get("name", "").lower()
            crit_id = crit.get("id", "").lower()
            
            # Determine if this criterion is a color shade or pack/size/style dimension
            if "color" in crit_name or "color" in crit_id or "colour" in crit_name or "colour" in crit_id:
                dim_type = "color"
            else:
                dim_type = "size"  # Default for pack_size, count, volume, size, etc.
                
            for item in crit.get("variantList", []):
                v_id = item.get("id")
                v_name = item.get("name")
                v_imgs = item.get("images", [])
                if v_id and v_name:
                    variant_ref_to_dimension[v_id] = {
                        "type": dim_type,
                        "name": v_name
                    }
                # Map swatch item's specific images
                if v_id and v_imgs:
                    color_ref_to_images[v_id] = [image_id_to_url.get(img_id) for img_id in v_imgs if image_id_to_url.get(img_id)]

        if not variants_map:
            self.logger.info("No variations found in variantsMap - yielding single product.")
            single_variant_id = product.get("usItemId") or product.get("itemId") or parent_id
            v_reviews_url = f"https://www.walmart.com/reviews/product/{single_variant_id}?entryPoint=itemSnapshot"
            yield self._yield_product_item(
                parent_id=parent_id,
                title=title,
                price=self._clean_price(product),
                rating=rating,
                review_count=review_count,
                availability=self._clean_status(product),
                category=category,
                color="",
                size="",
                variant_id=single_variant_id,
                url=response.url,
                brand=brand,
                image_url=image_url,
                reviews_url=v_reviews_url,
                product_specs=product_specs,
                offers=offers,
                images=global_images,
                galleries=global_gallery,
                description=description,
                directions=directions_list,
                ingredients=ingredients_data
            )
            return

        self.logger.info(f"Found {len(variants_map)} variations in Walmart JSON variantsMap.")

        # Yield each variant details from variantsMap
        for p_id, v_data in variants_map.items():
            variant_id = v_data.get("usItemId") or v_data.get("id")
            if not variant_id:
                continue

            # Extract color and size from references using lookup map
            color = ""
            size = ""
            variant_gallery = []
            for v_ref in v_data.get("variants", []):
                dim_info = variant_ref_to_dimension.get(v_ref)
                if not dim_info:
                    continue
                
                if dim_info["type"] == "color":
                    color = dim_info["name"]
                elif dim_info["type"] == "size":
                    size = dim_info["name"]
                
                # Fetch variant images from swatch mapping
                if v_ref in color_ref_to_images:
                    variant_gallery.extend(color_ref_to_images[v_ref])

            if not variant_gallery:
                variant_gallery = global_gallery
            variant_images = [variant_gallery[0]] if variant_gallery else global_images

            # Price
            price_str = v_data.get("priceInfo", {}).get("currentPrice", {}).get("priceString")
            if not price_str:
                price_val = v_data.get("priceInfo", {}).get("currentPrice", {}).get("price")
                price_str = f"${price_val:.2f}" if price_val else "$0.00"

            # Status
            status = "In Stock" if v_data.get("availabilityStatus") == "IN_STOCK" else "Currently unavailable"

            # Clean URL
            rel_url = v_data.get("productUrl", "")
            url = f"https://www.walmart.com{rel_url}" if rel_url else f"https://www.walmart.com/ip/{variant_id}"
            v_reviews_url = f"https://www.walmart.com/reviews/product/{variant_id}?entryPoint=itemSnapshot"

            yield self._yield_product_item(
                parent_id=parent_id,
                title=title,
                price=price_str,
                rating=rating,
                review_count=review_count,
                availability=status,
                category=category,
                color=color,
                size=size,
                variant_id=variant_id,
                url=url,
                brand=brand,
                image_url=variant_images[0] if variant_images else image_url,
                reviews_url=v_reviews_url,
                product_specs=product_specs,
                offers=offers,
                images=variant_images,
                galleries=variant_gallery,
                description=description,
                directions=directions_list,
                ingredients=ingredients_data
            )

    def _yield_product_item(self, parent_id, title, price, rating, review_count, availability, category, color, size, variant_id, url,
                            brand, image_url, reviews_url, product_specs, offers, images, galleries,
                            description, directions, ingredients):
        loader = ProductLoader(item=ProductItem())
        loader.add_value("title", title)
        loader.add_value("price", price)
        loader.add_value("rating", rating)
        loader.add_value("review_count", review_count)
        loader.add_value("availability", availability)
        loader.add_value("category", category)
        loader.add_value("color", color)
        loader.add_value("size", size)
        loader.add_value("variant_asin", str(variant_id))
        loader.add_value("parent_asin", str(parent_id))
        loader.add_value("url", url)
        
        # Expanded rich SaaS fields
        loader.add_value("brand", brand)
        loader.add_value("image_url", image_url)
        loader.add_value("reviews_url", reviews_url)
        loader.add_value("product_specs", product_specs)
        loader.add_value("images", images)
        loader.add_value("galleries", galleries)
        loader.add_value("description", description)
        loader.add_value("directions", directions)
        loader.add_value("ingredients", ingredients)
        
        # Ensure first offer's price matches this variant's price
        variant_offers = list(offers)
        if variant_offers:
            variant_offers[0] = dict(variant_offers[0])
            variant_offers[0]["price"] = price
        loader.add_value("offers", variant_offers)
        
        return loader.load_item()

    def _clean_price(self, product):
        price_val = product.get("priceInfo", {}).get("currentPrice", {}).get("price")
        if price_val:
            return f"${price_val:.2f}"
        return "$0.00"

    def _clean_status(self, product):
        status = product.get("inventory", {}).get("status", "")
        if status == "IN_STOCK":
            return "In Stock"
        return "Currently unavailable"


