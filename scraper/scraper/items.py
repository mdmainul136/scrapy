import scrapy
from itemloaders import ItemLoader
from itemloaders.processors import TakeFirst, MapCompose, Identity

# Custom processor to cleanly strip text whitespace
def clean_strip(value):
    if value and isinstance(value, str):
        return value.strip()
    return value

class ScraperItem(scrapy.Item):
    # define the fields for your item here like:
    # name = scrapy.Field()
    pass


class ProductItem(scrapy.Item):
    title = scrapy.Field()        # product name
    price = scrapy.Field()        # price (string, e.g. "$29.99")
    rating = scrapy.Field()       # star rating
    review_count = scrapy.Field() # number of reviews
    availability = scrapy.Field() # in stock / out of stock
    category = scrapy.Field()     # breadcrumb category
    color = scrapy.Field()        # color variation (if any)
    size = scrapy.Field()         # size variation (if any)
    variant_asin = scrapy.Field() # ASIN of this specific variant
    parent_asin = scrapy.Field()  # ASIN of the parent listing crawled
    url = scrapy.Field()          # canonical product URL
    
    # Expanded Rich SaaS Fields
    brand = scrapy.Field()        # product brand (productByLine)
    image_url = scrapy.Field()    # product image (productImage)
    reviews_url = scrapy.Field()  # reviews URL
    product_specs = scrapy.Field() # specifications list (productInformation)
    offers = scrapy.Field()       # detailed offers array
    images = scrapy.Field()       # product images list
    galleries = scrapy.Field()    # product image gallery
    description = scrapy.Field()  # product description (productDetails)
    directions = scrapy.Field()   # product directions (directions)
    ingredients = scrapy.Field()  # product ingredients (ingredients)
    swatch = scrapy.Field()       # tiny swatch image URL for the color variation
    is_representative = scrapy.Field()  # True if this item was directly crawled (not a sibling)
    price_per_unit = scrapy.Field()  # unit price, e.g. "$0.51 / Count"


class ProductLoader(ItemLoader):
    # Ditch repetitive list/array outputs and get the first element automatically!
    default_output_processor = TakeFirst()
    
    # Keep arrays/lists/dicts intact without TakeFirst!
    product_specs_out = Identity()
    offers_out = Identity()
    images_out = Identity()
    galleries_out = Identity()
    directions_out = Identity()
    ingredients_out = Identity()
    
    # Strip whitespace from every text field automatically
    title_in = MapCompose(clean_strip)
    price_in = MapCompose(clean_strip)
    price_per_unit_in = MapCompose(clean_strip)
    rating_in = MapCompose(clean_strip)
    review_count_in = MapCompose(clean_strip)
    availability_in = MapCompose(clean_strip)
    category_in = MapCompose(clean_strip)
    color_in = MapCompose(clean_strip)
    size_in = MapCompose(clean_strip)
    variant_asin_in = MapCompose(clean_strip)
    parent_asin_in = MapCompose(clean_strip)
    url_in = MapCompose(clean_strip)
    brand_in = MapCompose(clean_strip)
    image_url_in = MapCompose(clean_strip)
    reviews_url_in = MapCompose(clean_strip)
    swatch_in = MapCompose(clean_strip)


