"""
Product Spider — books.toscrape.com
====================================
Practice site designed for scraping.  Collects:
  - title, price, rating, availability, category, url

Run:
    scrapy crawl products
    scrapy crawl products -s CLOSESPIDER_ITEMCOUNT=50   # only 50 items
    scrapy crawl products -a category=mystery           # single category

Output files are written to the output/ folder:
    output/products.csv
    output/products.json
"""

import scrapy
from scraper.items import ProductItem


RATING_MAP = {
    "One": "1",
    "Two": "2",
    "Three": "3",
    "Four": "4",
    "Five": "5",
}


class ProductsSpider(scrapy.Spider):
    name = "products"
    allowed_domains = ["books.toscrape.com"]

    # Allow filtering by category via -a category=<slug>
    def __init__(self, category=None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if category:
            self.start_urls = [
                f"http://books.toscrape.com/catalogue/category/books/{category}/index.html"
            ]
        else:
            self.start_urls = ["http://books.toscrape.com/"]

    # ------------------------------------------------------------------ #
    # Homepage → follow each category link in the sidebar nav             #
    # ------------------------------------------------------------------ #
    def parse(self, response):
        for href in response.css("ul.nav-list li ul li a::attr(href)").getall():
            yield response.follow(href, callback=self.parse_category)

    # ------------------------------------------------------------------ #
    # Category page → extract product links + handle pagination           #
    # ------------------------------------------------------------------ #
    def parse_category(self, response):
        # Determine category from breadcrumb
        crumbs = response.css("ul.breadcrumb li::text").getall()
        category = crumbs[-1].strip() if crumbs else "Unknown"

        # Follow every product detail link on this page
        for href in response.css("article.product_pod h3 a::attr(href)").getall():
            yield response.follow(
                href,
                callback=self.parse_product,
                cb_kwargs={"category": category},
            )

        # Pagination: follow "next" button
        next_page = response.css("li.next a::attr(href)").get()
        if next_page:
            yield response.follow(
                next_page,
                callback=self.parse_category,
            )

    # ------------------------------------------------------------------ #
    # Product detail page → build ProductItem                             #
    # ------------------------------------------------------------------ #
    def parse_product(self, response, category="Unknown"):
        table = {
            row.css("th::text").get(): row.css("td::text").get()
            for row in response.css("table.table-striped tr")
        }

        rating_word = response.css("p.star-rating::attr(class)").get("").split()[-1]

        item = ProductItem(
            title=response.css("h1::text").get("").strip(),
            price=response.css("p.price_color::text").get("").strip(),
            rating=RATING_MAP.get(rating_word, rating_word),
            availability=table.get("Availability", "").strip(),
            category=category,
            url=response.url,
        )
        yield item
