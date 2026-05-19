# Define your item pipelines here
#
# Don't forget to add your pipeline to the ITEM_PIPELINES setting
# See: https://docs.scrapy.org/en/latest/topics/item-pipeline.html

import csv
import json
import os
import re
from collections import Counter
from itemadapter import ItemAdapter


class GroupedExportPipeline:
    """
    Collects all scraped variations, groups them by size/primary variation,
    and exports nested JSON and size-grouped CSV files. Highly resilient
    and marketplace-agnostic.
    """

    def __init__(self):
        self.items = []
        self.size_to_price = {}
        self.color_to_image = {}
        self.size_prices_list = {}

    @classmethod
    def from_crawler(cls, crawler):
        instance = cls()
        instance._output_dir = crawler.settings.get("OUTPUT_DIR", "output")
        return instance

    def open_spider(self, spider):
        self.items = []
        self.size_to_price = {}
        self.color_to_image = {}
        self.size_prices_list = {}

    def normalize_size(self, sz):
        if not sz:
            return "Standard"
        sz_norm = str(sz).lower().replace(".", "").replace("fl oz", "oz").replace("fluid ounce", "oz").replace("fluid ounces", "oz").replace("ounce", "oz").replace("ounces", "oz")
        return " ".join(sz_norm.split()).title()

    def process_item(self, item, spider):
        item_dict = dict(ItemAdapter(item).asdict())
        self.items.append(item_dict)
        
        # Populate maps from representative items
        # If 'is_representative' is not present, default to True (works for all spiders)
        is_rep = item_dict.get("is_representative", True)
        if is_rep:
            size = item_dict.get("size") or item_dict.get("style")
            price = item_dict.get("price")
            if size and price and price != "N/A" and price != "":
                norm_size = self.normalize_size(size)
                if norm_size not in self.size_prices_list:
                    self.size_prices_list[norm_size] = []
                self.size_prices_list[norm_size].append(price)
                
            color = item_dict.get("color") or item_dict.get("colour")
            swatch = item_dict.get("swatch") or item_dict.get("image_url") or item_dict.get("imageUrl")
            if color and swatch:
                self.color_to_image[color.strip().lower()] = swatch
            
        return item

    def close_spider(self, spider):
        if not self.items:
            spider.logger.warning("No items scraped to export.")
            return

        # Check if the items contain any common identifier fields
        id_keys = {"parent_asin", "variant_asin", "itemId", "productId", "usItemId", "variant_id", "productUrl", "url"}
        if not any(any(k in item for k in id_keys) for item in self.items):
            spider.logger.info("No standard product identifier fields found. Skipping GroupedExportPipeline export.")
            return

        # Deduplicate and merge items by variant_id to prioritize crawled representative items (with prices)
        unique_items = {}
        for item in self.items:
            variant_id = (item.get("variant_asin") or item.get("usItemId") or item.get("variant_id") or item.get("itemId") or "").strip()
            if not variant_id:
                unique_items[len(unique_items)] = item
                continue
            
            if variant_id not in unique_items:
                unique_items[variant_id] = item
            else:
                existing = unique_items[variant_id]
                existing_price = (existing.get("price") or "").strip()
                new_price = (item.get("price") or "").strip()
                
                # Update to keep the item with a valid price, or if it is representative
                if new_price and new_price != "N/A" and (not existing_price or existing_price == "N/A"):
                    unique_items[variant_id] = item
                elif item.get("is_representative") and not existing.get("is_representative"):
                    unique_items[variant_id] = item

        # Group variations by parent ID, and then by size (deduplicated and normalized)
        grouped = {}

        for item in unique_items.values():
            parent_id = (item.get("parent_asin") or item.get("itemId") or item.get("productId") or "Unknown_Product").strip()
            raw_size = (item.get("size") or item.get("style") or "").strip()
            size = self.normalize_size(raw_size)
            
            if parent_id not in grouped:
                grouped[parent_id] = {}
            if size not in grouped[parent_id]:
                grouped[parent_id][size] = []
            
            grouped[parent_id][size].append(item)

        # Compute the mode price (most frequent price) for each size
        self.size_to_price = {}
        spider.logger.info(f"[GroupedExportPipeline] Raw crawled prices per size: {self.size_prices_list}")
        for sz, prices in self.size_prices_list.items():
            if prices:
                most_common = Counter(prices).most_common(1)
                if most_common:
                    self.size_to_price[sz] = most_common[0][0]
                    spider.logger.info(f"[GroupedExportPipeline] Computed mode price for size '{sz}': {most_common[0][0]} (from samples: {prices})")

        os.makedirs(self._output_dir, exist_ok=True)

        # Create structured grouped items matching user schema
        size_grouped_json = {}

        for parent_id, size_groups in grouped.items():
            for size, size_items in size_groups.items():
                first = size_items[0]
                
                # Dynamic extraction and grouping of variations
                variations_list = []
                for item in size_items:
                    color_val = item.get("color") or item.get("colour") or ""
                    
                    # Resolve color image from global mapping or current item
                    swatch_raw = self.color_to_image.get(color_val.strip().lower()) or item.get("swatch") or item.get("image_url") or item.get("imageUrl") or ""
                    clean_swatch = ""
                    if swatch_raw:
                        if "media-amazon.com" in swatch_raw:
                            clean_swatch = re.sub(r"\._[A-Z0-9_,]+_\.", ".", swatch_raw).strip()
                        else:
                            clean_swatch = swatch_raw.strip()
                    
                    # Resolve price: prefer the item's own crawled price, fall back to size-specific mode price, then any valid sibling price
                    item_price = (item.get("price") or "").strip()
                    resolved_price = ""
                    if item_price and item_price != "N/A":
                        resolved_price = item_price
                    else:
                        resolved_price = (self.size_to_price.get(size) or "").strip()
                    
                    if not resolved_price or resolved_price == "N/A":
                        for sib_item in size_items:
                            sib_price = (sib_item.get("price") or "").strip()
                            if sib_price and sib_price != "N/A":
                                resolved_price = sib_price
                                break
                    
                    variations_list.append({
                        "color": color_val,
                        "price": resolved_price,
                        "price_per_unit": item.get("price_per_unit") or "",
                        "variant_asin": item.get("variant_asin") or item.get("usItemId") or item.get("variant_id") or item.get("itemId") or "",
                        "url": item.get("url") or item.get("productUrl") or "",
                        "availability": item.get("availability") or "In Stock",
                        "color image ": clean_swatch or item.get("image_url") or item.get("imageUrl") or ""
                    })

                # Determine high-res image list for this size
                size_images = []
                # Try to use images list from any item of this size that has a valid populated image
                for item in size_items:
                    if item.get("images"):
                        size_images = item.get("images")
                        break
                    elif item.get("imageGallery"):
                        size_images = item.get("imageGallery")
                        break
                if not size_images:
                    size_images = first.get("images") or first.get("imageGallery") or []
                if not size_images:
                    main_img = first.get("image_url") or first.get("imageUrl")
                    if main_img:
                        size_images = [main_img]

                size_grouped_json[size] = {
                    "variations": variations_list,
                    "images": size_images
                }

        # 1. Export beautiful nested JSON file matching the exact target schema
        json_path = os.path.join(self._output_dir, "products.json")
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(size_grouped_json, f, indent=4, ensure_ascii=False)
        spider.logger.info(f"Successfully saved grouped JSON to {json_path}")

        # 2. Export size-grouped CSV file
        csv_path = os.path.join(self._output_dir, "products.csv")
        fields = ["parent_asin", "size", "variations"]
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()
            for parent_id, size_groups in grouped.items():
                for size, size_items in size_groups.items():
                    size_block = size_grouped_json.get(size)
                    if not size_block:
                        continue
                    var_strs = []
                    for v in size_block["variations"]:
                        color = v["color"] or "Default"
                        var_strs.append(f"{color}: {v['price']} ({v['variant_asin']})")
                    
                    csv_row = {
                        "parent_asin": parent_id,
                        "size": size,
                        "variations": " | ".join(var_strs)
                    }
                    writer.writerow(csv_row)
        spider.logger.info(f"Successfully saved grouped CSV to {csv_path}")
