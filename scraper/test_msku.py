import re
import json

html = open(r'c:\Users\User\Desktop\project file\scrapy\scraper\ebay_debug.html', encoding='utf-8').read()

# Find the start of the MSKU object
start_idx = html.find('"MSKU":{"_type":"VariationViewModel"')
if start_idx != -1:
    # Start capturing from the first {
    json_str = html[start_idx + 7:]
    
    # Simple brace matching to extract the JSON object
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
        data = json.loads(extracted)
        print("Variations Found:")
        for menu in data.get('selectMenus', []):
            label = menu.get('displayLabel', 'Options')
            options = []
            for vid in menu.get('menuItemValueIds', []):
                val_name = data.get('menuItemMap', {}).get(str(vid), {}).get('valueName')
                if val_name:
                    options.append(val_name)
            print(f"{label} -> {options}")
    else:
        print("Could not find end of JSON object")
else:
    print("MSKU start not found")
