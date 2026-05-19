# Scraper

Starter Scrapy project scaffolded in a local virtual environment.

## Setup

Use the project-local virtual environment:

```powershell
cd "C:\Users\User\Desktop\project file\scrapy\scraper"
..\.venv\Scripts\python.exe -m scrapy list
```

## Run the sample spider

```powershell
cd "C:\Users\User\Desktop\project file\scrapy\scraper"
..\.venv\Scripts\python.exe -m scrapy crawl quotes
```

## Export to CSV

```powershell
cd "C:\Users\User\Desktop\project file\scrapy\scraper"
..\.venv\Scripts\python.exe -m scrapy crawl quotes -O quotes.csv
```

## Notes

- `ROBOTSTXT_OBEY = True` is enabled.
- `DOWNLOAD_DELAY = 1` and AutoThrottle are enabled for safer crawling.
- The project uses the local `.venv` created in the workspace root.
