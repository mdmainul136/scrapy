# Implementation Plan - SaaS MVP Price Tracker API

Our goal is to wrap our premium Amazon & Walmart crawler suite into a functional, production-ready **SaaS MVP Backend API** using **FastAPI** and a local **SQLite database** (which tracks products, price history, and alerts).

---

## User Review Required

Please review the proposed API design and database schema. 

> [!IMPORTANT]
> **Subprocess Scrapy Execution:** To prevent Twisted Reactor conflicts (where Scrapy's reactor cannot be restarted in the same thread), FastAPI will execute Scrapy crawls in isolated background subprocesses. This is the industry-standard method for hosting Scrapy in web frameworks, ensuring absolute stability.

> [!TIP]
> **SQLite Database:** We will use SQLite for the MVP database. It requires no installation, is lightning-fast, and stores all price historical records dynamically.

---

## Proposed Changes

We will introduce a clean, modular SaaS structure in our repository root:

```text
c:\Users\User\Desktop\project file\scrapy\
├── backend/                  <-- [NEW] SaaS FastAPI Microservice
│   ├── app.py                <-- [NEW] Main FastAPI web server & endpoints
│   ├── database.py           <-- [NEW] SQLAlchemy Models, SQLite connection
│   └── tracker.py            <-- [NEW] Asynchronous subprocess Scrapy runner
├── requirements.txt          <-- [MODIFY] Add fastapi, uvicorn, sqlalchemy
```

### 1. Database Schema (`database.py`)
We will create three relational tables:
* **`tracked_products`**: Stores unique product families being monitored.
  * Fields: `id`, `url`, `retailer` (amazon/walmart), `parent_id`, `title`, `size`, `category`, `last_price`, `availability`, `created_at`.
* **`price_history`**: Tracks price fluctuations over time for charting.
  * Fields: `id`, `product_id`, `price`, `availability`, `date_checked`.
* **`alerts`**: Logs price drop events.
  * Fields: `id`, `product_id`, `old_price`, `new_price`, `message`, `created_at`.

---

### 2. API Endpoints (`app.py`)

We will implement the following endpoints to power a SaaS dashboard:

| Endpoint | Method | Description |
|---|---|---|
| `POST /api/track` | `POST` | Add a new Amazon/Walmart URL. Triggers an instant background crawl to scrape details, saves it to database. |
| `GET /api/products` | `GET` | Retrieve all tracked products (with latest price and stock). |
| `GET /api/products/{id}/history` | `GET` | Get historical prices for a product (perfect for charts!). |
| `GET /api/alerts` | `GET` | Get price drop notifications. |
| `POST /api/crawl-all` | `POST` | Trigger a background scan of all active products in the database to update prices. |

---

### 3. Subprocess Scrapy Runner (`tracker.py`)
This module uses python's asynchronous subprocess library to trigger crawls safely:
```python
import asyncio
import subprocess

async def run_crawl_async(url: str):
    # Runs the Scrapy CLI in a separate process, saving outputs dynamically
    cmd = [
        "python", "-m", "scrapy", "crawl", 
        "walmart" if "walmart.com" in url else "amazon",
        "-a", f"url={url}"
    ]
    process = await asyncio.create_subprocess_exec(
        *cmd,
        cwd="scraper",
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE
    )
    stdout, stderr = await process.communicate()
    return process.returncode
```

---

## Verification Plan

### Automated/Manual API Tests
1. Run the FastAPI development server:
   ```powershell
   cd backend
   uvicorn app:app --reload
   ```
2. Open interactive Swagger API docs at `http://127.0.0.1:8000/docs`.
3. Submit a Walmart URL to `POST /api/track` and verify:
   * Background crawl begins seamlessly.
   * Product details are parsed and added to SQLite.
4. Retrieve the products listing and price history database records.
