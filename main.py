from __future__ import annotations

import importlib.util
import json
import re
import shutil
import sqlite3
import threading
import traceback
import uuid
from datetime import date
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from html import unescape
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional
from urllib.parse import unquote
from urllib.parse import urlencode

try:
    from fastapi import BackgroundTasks, FastAPI, HTTPException, Query
    from fastapi.middleware.cors import CORSMiddleware
    from pydantic import BaseModel, Field
except ModuleNotFoundError as exc:  # pragma: no cover - only used before dependencies are installed.
    raise SystemExit(
        "Missing backend dependencies. Run: pip install -r requirements.txt"
    ) from exc


BACKEND_DIR = Path(__file__).resolve().parent
PROJECT_DIR = BACKEND_DIR.parent
DATABASE_DIR = PROJECT_DIR / "database"
DATABASE_PATH = DATABASE_DIR / "tiktok_datahub.sqlite3"
LEGACY_SCRAPER_PATH = BACKEND_DIR / "1.py"
LEGACY_DATABASE_PATH = BACKEND_DIR / "database" / "tiktok_datahub.sqlite3"

_scraper_module: Any = None
_scraper_lock = threading.Lock()


@asynccontextmanager
async def lifespan(app: FastAPI) -> Any:
    init_db()
    yield


app = FastAPI(title="TikTok DataHub API", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://0.0.0.0:3000",
        "http://localhost:18651",
        "http://127.0.0.1:18651",
        "http://0.0.0.0:18651",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class CrawlAccountsRequest(BaseModel):
    accounts: Any = Field(default=None, description="Account text or account array")
    handles: Any = Field(default=None, description="Alias for accounts")
    video_limit: int = Field(default=50, ge=1, le=500)
    product_country: str = Field(default="AUTO")
    concurrency: int = Field(default=5, ge=1, le=20)
    include_raw: bool = False


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def today_str() -> str:
    return datetime.now().date().isoformat()


def json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def json_loads(value: Any, default: Any = None) -> Any:
    if value in (None, ""):
        return default
    try:
        return json.loads(value)
    except Exception:
        return default


def as_int(value: Any, default: int = 0) -> int:
    try:
        if value in (None, ""):
            return default
        return int(float(str(value).replace(",", "").strip()))
    except Exception:
        return default


def as_float(value: Any, default: float = 0.0) -> float:
    try:
        if value in (None, ""):
            return default
        return float(str(value).replace(",", "").strip())
    except Exception:
        return default


def truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return int(value) != 0
    text = str(value or "").strip().lower()
    return text in {"1", "true", "yes", "y", "on", "是", "有"} or text.startswith("\u662f") or text.startswith("\u93c4")


def normalize_country(value: Any) -> str:
    country = str(value or "").strip().upper()
    return country if country in {"US", "MX"} else ""


def scoped_entity_id(raw_id: Any, country: str) -> str:
    text = str(raw_id or "").strip()
    if not text:
        return ""
    text = re.sub(r"^(US|MX):", "", text, flags=re.IGNORECASE)
    country_code = normalize_country(country)
    return f"{country_code}:{text}" if country_code else text


def unscoped_entity_id(value: Any) -> str:
    return re.sub(r"^(US|MX):", "", str(value or ""), flags=re.IGNORECASE)


def get_connection() -> sqlite3.Connection:
    DATABASE_DIR.mkdir(parents=True, exist_ok=True)
    if LEGACY_DATABASE_PATH.exists() and not DATABASE_PATH.exists():
        shutil.move(str(LEGACY_DATABASE_PATH), str(DATABASE_PATH))
    conn = sqlite3.connect(DATABASE_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.execute("PRAGMA temp_store = MEMORY")
    return conn


def ensure_column(conn: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    columns = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in columns:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def init_db() -> None:
    with get_connection() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS accounts (
                id TEXT PRIMARY KEY,
                sec_uid TEXT DEFAULT '',
                username TEXT NOT NULL,
                nickname TEXT DEFAULT '',
                signature TEXT DEFAULT '',
                estimated_register_time TEXT DEFAULT '',
                followers INTEGER DEFAULT 0,
                following_count INTEGER DEFAULT 0,
                total_likes INTEGER DEFAULT 0,
                total_videos INTEGER DEFAULT 0,
                homepage_url TEXT DEFAULT '',
                avatar TEXT DEFAULT '',
                has_showcase INTEGER DEFAULT 0,
                risk_level TEXT DEFAULT 'LOW',
                ai_content_ratio REAL DEFAULT 0,
                real_content_ratio REAL DEFAULT 1,
                ad_video_ratio REAL DEFAULT 0,
                country TEXT DEFAULT '',
                last_updated TEXT NOT NULL,
                status TEXT DEFAULT 'ACTIVE',
                raw_json TEXT DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_accounts_username
                ON accounts(username);
            CREATE INDEX IF NOT EXISTS idx_accounts_sec_uid
                ON accounts(sec_uid);
            CREATE INDEX IF NOT EXISTS idx_accounts_country
                ON accounts(country);
            CREATE INDEX IF NOT EXISTS idx_accounts_updated
                ON accounts(updated_at);

            CREATE TABLE IF NOT EXISTS videos (
                id TEXT PRIMARY KEY,
                account_id TEXT NOT NULL,
                product_id TEXT DEFAULT '',
                title TEXT DEFAULT '',
                url TEXT DEFAULT '',
                cover_url TEXT DEFAULT '',
                duration INTEGER DEFAULT 0,
                publish_date TEXT DEFAULT '',
                play_count INTEGER DEFAULT 0,
                digg_count INTEGER DEFAULT 0,
                comment_count INTEGER DEFAULT 0,
                share_count INTEGER DEFAULT 0,
                collect_count INTEGER DEFAULT 0,
                is_ad INTEGER DEFAULT 0,
                quality_score REAL DEFAULT 0,
                video_major_category TEXT DEFAULT '',
                video_minor_category TEXT DEFAULT '',
                attached_product_ids TEXT DEFAULT '[]',
                product_categories_summary TEXT DEFAULT '',
                product_category_paths_summary TEXT DEFAULT '',
                product_details TEXT DEFAULT '[]',
                is_ai_generated INTEGER DEFAULT 0,
                tags TEXT DEFAULT '[]',
                status TEXT DEFAULT 'NORMAL',
                views_3d_growth REAL DEFAULT 0,
                views_7d_growth REAL DEFAULT 0,
                video_age_day INTEGER DEFAULT NULL,
                video_lifecycle_type TEXT DEFAULT '',
                country TEXT DEFAULT '',
                first_seen_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL,
                raw_json TEXT DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_videos_account
                ON videos(account_id);
            CREATE INDEX IF NOT EXISTS idx_videos_publish_date
                ON videos(publish_date);
            CREATE INDEX IF NOT EXISTS idx_videos_play_count
                ON videos(play_count);
            CREATE INDEX IF NOT EXISTS idx_videos_country
                ON videos(country);
            CREATE INDEX IF NOT EXISTS idx_videos_is_ad
                ON videos(is_ad);

            CREATE TABLE IF NOT EXISTS video_products (
                video_id TEXT NOT NULL,
                product_id TEXT NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY(video_id, product_id)
            );

            CREATE INDEX IF NOT EXISTS idx_video_products_product
                ON video_products(product_id);

            CREATE TABLE IF NOT EXISTS products (
                id TEXT PRIMARY KEY,
                name TEXT DEFAULT '',
                category1 TEXT DEFAULT '',
                category2 TEXT DEFAULT '',
                category3 TEXT DEFAULT '',
                price REAL DEFAULT 0,
                heat_level TEXT DEFAULT 'C',
                total_sales INTEGER DEFAULT 0,
                growth_rate_3d REAL DEFAULT 0,
                growth_rate_7d REAL DEFAULT 0,
                video_count INTEGER DEFAULT 0,
                account_coverage INTEGER DEFAULT 0,
                image_url TEXT DEFAULT '',
                seller_id TEXT DEFAULT '',
                sku_count TEXT DEFAULT '',
                product_url TEXT DEFAULT '',
                shop_name TEXT DEFAULT '',
                rating TEXT DEFAULT '',
                yesterday_sales TEXT DEFAULT '',
                info_status TEXT DEFAULT '',
                info_error TEXT DEFAULT '',
                country TEXT DEFAULT '',
                first_seen_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL,
                raw_json TEXT DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_products_heat
                ON products(heat_level);
            CREATE INDEX IF NOT EXISTS idx_products_country
                ON products(country);
            CREATE INDEX IF NOT EXISTS idx_products_updated
                ON products(updated_at);

            CREATE TABLE IF NOT EXISTS account_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account_id TEXT NOT NULL,
                snapshot_date TEXT NOT NULL,
                followers INTEGER DEFAULT 0,
                following_count INTEGER DEFAULT 0,
                total_likes INTEGER DEFAULT 0,
                total_videos INTEGER DEFAULT 0,
                raw_json TEXT DEFAULT '{}',
                created_at TEXT NOT NULL,
                UNIQUE(account_id, snapshot_date)
            );

            CREATE INDEX IF NOT EXISTS idx_account_snapshots_date
                ON account_snapshots(snapshot_date);

            CREATE TABLE IF NOT EXISTS video_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                video_id TEXT NOT NULL,
                snapshot_date TEXT NOT NULL,
                play_count INTEGER DEFAULT 0,
                digg_count INTEGER DEFAULT 0,
                comment_count INTEGER DEFAULT 0,
                share_count INTEGER DEFAULT 0,
                collect_count INTEGER DEFAULT 0,
                raw_json TEXT DEFAULT '{}',
                created_at TEXT NOT NULL,
                UNIQUE(video_id, snapshot_date)
            );

            CREATE INDEX IF NOT EXISTS idx_video_snapshots_date
                ON video_snapshots(snapshot_date);
            CREATE INDEX IF NOT EXISTS idx_video_snapshots_video
                ON video_snapshots(video_id);

            CREATE TABLE IF NOT EXISTS crawl_jobs (
                id TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                handles TEXT NOT NULL,
                video_limit INTEGER DEFAULT 50,
                product_country TEXT DEFAULT 'AUTO',
                total_accounts INTEGER DEFAULT 0,
                succeeded INTEGER DEFAULT 0,
                failed INTEGER DEFAULT 0,
                error TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                started_at TEXT DEFAULT '',
                finished_at TEXT DEFAULT ''
            );
            """
        )
        ensure_column(conn, "videos", "video_age_day", "INTEGER DEFAULT NULL")
        ensure_column(conn, "videos", "video_lifecycle_type", "TEXT DEFAULT ''")
        ensure_column(conn, "products", "product_url", "TEXT DEFAULT ''")
        ensure_column(conn, "products", "shop_name", "TEXT DEFAULT ''")
        ensure_column(conn, "products", "rating", "TEXT DEFAULT ''")
        ensure_column(conn, "products", "yesterday_sales", "TEXT DEFAULT ''")
        ensure_column(conn, "products", "info_status", "TEXT DEFAULT ''")
        ensure_column(conn, "products", "info_error", "TEXT DEFAULT ''")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_videos_lifecycle ON videos(video_lifecycle_type)")
        backfill_video_lifecycle(conn)


def value_by_key_fragments(data: Dict[str, Any], *fragments: str, default: Any = "") -> Any:
    lowered = [fragment.lower() for fragment in fragments if fragment]
    for key, value in data.items():
        key_text = str(key).lower()
        if any(fragment in key_text for fragment in lowered) or any(key_text in fragment for fragment in lowered):
            return value
    return default


def first_string_containing(data: Dict[str, Any], fragment: str) -> str:
    for value in data.values():
        if isinstance(value, str) and fragment in value:
            return value
    return ""


def iter_nested_dicts(value: Any) -> Iterable[Dict[str, Any]]:
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from iter_nested_dicts(child)
    elif isinstance(value, list):
        for child in value:
            yield from iter_nested_dicts(child)


def find_author_payload(result: Dict[str, Any]) -> Dict[str, Any]:
    best: Dict[str, Any] = {}
    best_score = 0
    for candidate in iter_nested_dicts(result):
        keys = " ".join(str(key).lower() for key in candidate.keys())
        text = json_dumps(candidate).lower()
        score = 0
        for fragment in ("secuid", "uniqueid", "nickname", "signature", "follower"):
            if fragment in keys:
                score += 3
            elif fragment in text:
                score += 1
        for fragment in ("作者", "浣滆", "粉丝", "绮"):
            if fragment in keys:
                score += 2
        if "tiktok.com/@" in text:
            score += 1
        if score > best_score:
            best = candidate
            best_score = score
    return best


def looks_like_video_payload_list(value: Any) -> bool:
    if not isinstance(value, list) or not value or not all(isinstance(item, dict) for item in value):
        return False
    return any(
        "/video/" in json_dumps(item) or value_by_key_fragments(item, "video_id", "视频编号", default="")
        for item in value[:3]
    )


def find_video_payloads(result: Dict[str, Any]) -> List[Dict[str, Any]]:
    for key in ("videos", "videoList", "items", "视频列表"):
        value = result.get(key)
        if looks_like_video_payload_list(value):
            return value
    for value in result.values():
        if looks_like_video_payload_list(value):
            return value
    for candidate in iter_nested_dicts(result):
        for value in candidate.values():
            if looks_like_video_payload_list(value):
                return value
    return []


def parse_handle_from_url(url: str) -> str:
    text = unquote(str(url or "")).strip()
    match = re.search(r"(?:^|[./])@([A-Za-z0-9._-]+)", text, flags=re.IGNORECASE)
    if match:
        return match.group(1)
    return ""


def clean_tiktok_handle(value: Any) -> str:
    text = unescape(unquote(str(value or ""))).strip()
    if not text:
        return ""
    text = text.strip().strip("\"'`，,;；")
    text = text.rstrip("/").split("?", 1)[0].split("#", 1)[0]
    handle = parse_handle_from_url(text)
    if not handle and text.startswith("@"):
        handle = text[1:]
    if not handle:
        handle = text
    handle = handle.strip().strip("@").strip()
    if handle.lower() in {"https:", "http:", "www.tiktok.com", "tiktok.com"}:
        return ""
    return handle if re.fullmatch(r"[A-Za-z0-9._-]{2,64}", handle) else ""


def parse_video_id_from_url(url: str) -> str:
    match = re.search(r"/video/(\d+)", url or "")
    return match.group(1) if match else ""


def parse_product_ids(value: Any) -> List[str]:
    ids: List[str] = []
    if isinstance(value, list):
        for item in value:
            if isinstance(item, dict):
                candidate = value_by_key_fragments(
                    item,
                    "product_id",
                    "productid",
                    "pid",
                    "商品编号",
                    "商品id",
                    "鍟嗗搧",
                    default="",
                )
                ids.extend(parse_product_ids(candidate))
            else:
                ids.extend(parse_product_ids(item))
    elif isinstance(value, str):
        ids.extend(re.findall(r"\d{5,}", value))
    elif value not in (None, ""):
        ids.extend(re.findall(r"\d{5,}", str(value)))

    deduped: List[str] = []
    for product_id in ids:
        if product_id not in deduped:
            deduped.append(product_id)
    return deduped


def extract_product_details(video_payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    details = value_by_key_fragments(
        video_payload,
        "productdetails",
        "商品明细",
        "鍟嗗搧鏄庣粏",
        "明细",
        default=[],
    )
    if not isinstance(details, list):
        return []
    return [normalize_legacy_product_detail(detail) for detail in details if isinstance(detail, dict)]


def split_legacy_summary(value: Any) -> List[str]:
    text = str(value or "").strip()
    if not text:
        return []
    parts = re.split(r"\s*\|\s*|\s*,\s*|\s*，\s*|\s*;\s*|\s*；\s*", text)
    return [part.strip() for part in parts if part.strip()]


def build_legacy_product_details(row: Dict[str, Any]) -> List[Dict[str, Any]]:
    product_ids = split_legacy_summary(row.get("带货商品编号"))
    if not product_ids:
        return []
    names = split_legacy_summary(row.get("商品名称汇总"))
    translated_names = split_legacy_summary(row.get("商品名称翻译汇总"))
    images = split_legacy_summary(row.get("商品图片链接汇总"))
    links = split_legacy_summary(row.get("商品链接汇总"))
    sellers = split_legacy_summary(row.get("卖家ID汇总"))
    sku_counts = split_legacy_summary(row.get("SKU数量汇总"))
    categories = split_legacy_summary(row.get("商品类目路径汇总")) or split_legacy_summary(row.get("商品类目汇总"))
    stores = split_legacy_summary(row.get("商品店铺汇总"))
    ratings = split_legacy_summary(row.get("商品评分汇总"))
    sales = split_legacy_summary(row.get("商品昨日销量汇总"))
    statuses = split_legacy_summary(row.get("商品信息抓取状态汇总"))
    errors = split_legacy_summary(row.get("商品信息抓取错误汇总"))
    details: List[Dict[str, Any]] = []
    for index, product_id in enumerate(product_ids):
        detail = {
            "商品编号": product_id,
            "商品名称": names[index] if index < len(names) else "",
            "商品名称翻译": translated_names[index] if index < len(translated_names) else "",
            "商品图片链接": images[index] if index < len(images) else "",
            "商品链接": links[index] if index < len(links) else "",
            "卖家ID": sellers[index] if index < len(sellers) else "",
            "SKU数量": sku_counts[index] if index < len(sku_counts) else "",
            "类目路径": categories[index] if index < len(categories) else (categories[0] if len(categories) == 1 else ""),
            "商品店铺": stores[index] if index < len(stores) else "",
            "商品评分": ratings[index] if index < len(ratings) else "",
            "商品昨日销量": sales[index] if index < len(sales) else "",
            "商品信息抓取状态": statuses[index] if index < len(statuses) else "",
            "商品信息抓取错误": errors[index] if index < len(errors) else "",
        }
        details.append(normalize_legacy_product_detail(detail))
    return details


def normalize_legacy_product_detail(detail: Dict[str, Any]) -> Dict[str, Any]:
    product_id = (
        detail.get("商品编号")
        or detail.get("product_id")
        or detail.get("productId")
        or detail.get("id")
        or ""
    )
    name = (
        detail.get("商品名称翻译")
        or detail.get("translated_name")
        or detail.get("name")
        or detail.get("title")
        or detail.get("商品名称")
        or ""
    )
    raw_name = detail.get("商品名称") or detail.get("title") or detail.get("name") or ""
    category_path = (
        detail.get("商品类目路径")
        or detail.get("类目路径")
        or detail.get("category_path")
        or detail.get("category")
        or detail.get("商品类目汇总")
        or ""
    )
    return {
        **detail,
        "product_id": product_id,
        "productid": product_id,
        "pid": product_id,
        "name": name,
        "title": name or raw_name,
        "raw_name": raw_name,
        "category": category_path,
        "category_path": category_path,
        "image_url": detail.get("商品图片链接") or detail.get("image_url") or "",
        "url": detail.get("商品链接") or detail.get("product_url") or detail.get("url") or "",
        "product_url": detail.get("商品链接") or detail.get("product_url") or detail.get("url") or "",
        "seller_id": detail.get("卖家ID") or detail.get("seller_id") or "",
        "sku_count": detail.get("SKU数量") or detail.get("sku_count") or "",
        "price": detail.get("商品价格") or detail.get("price") or 0,
        "shop_name": detail.get("商品店铺") or detail.get("shop_name") or detail.get("store") or "",
        "rating": detail.get("商品评分") or detail.get("rating") or "",
        "yesterday_sales": detail.get("商品昨日销量") or detail.get("yesterday_sales") or "",
        "info_status": detail.get("商品信息抓取状态") or detail.get("info_status") or "",
        "info_error": detail.get("商品信息抓取错误") or detail.get("info_error") or "",
    }


def adapt_legacy_scrape_result(result: Dict[str, Any], fallback_handle: str) -> Dict[str, Any]:
    if not isinstance(result, dict):
        return result
    author = result.get("作者信息")
    videos = result.get("视频列表")
    if not isinstance(author, dict) and not isinstance(videos, list):
        return result

    adapted_author: Dict[str, Any] = {}
    if isinstance(author, dict):
        adapted_author = {
            "uid": author.get("作者唯一编号", ""),
            "secUid": author.get("作者secUid", ""),
            "uniqueId": author.get("作者账号", fallback_handle),
            "username": author.get("作者账号", fallback_handle),
            "nickname": author.get("作者昵称", author.get("作者账号", fallback_handle)),
            "signature": author.get("作者签名", ""),
            "register": author.get("注册时间(编号推算)", ""),
            "homepage": author.get("作者主页链接", f"https://www.tiktok.com/@{fallback_handle}"),
            "followerCount": author.get("作者粉丝数", 0),
            "followingCount": author.get("作者关注数", 0),
            "heartCount": author.get("作者获赞数", 0),
            "videoCount": author.get("作者总视频数", 0),
        }

    adapted_videos: List[Dict[str, Any]] = []
    if isinstance(videos, list):
        for row in videos:
            if not isinstance(row, dict):
                continue
            raw_product_details = row.get("商品明细") if isinstance(row.get("商品明细"), list) else []
            product_details = [
                normalize_legacy_product_detail(detail)
                for detail in raw_product_details
                if isinstance(detail, dict)
            ]
            if not product_details:
                product_details = build_legacy_product_details(row)
            product_ids = parse_product_ids(row.get("带货商品编号", ""))
            for detail in product_details:
                product_ids.extend(parse_product_ids(detail))
            product_ids = list(dict.fromkeys(product_ids))
            adapted_videos.append(
                {
                    "video_id": row.get("视频编号", ""),
                    "url": row.get("视频链接", ""),
                    "title": row.get("视频文案", ""),
                    "cover": row.get("封面链接", ""),
                    "duration": row.get("时长秒", 0),
                    "publish": row.get("发布日期", ""),
                    "playcount": row.get("播放量", 0),
                    "digg": row.get("点赞量", 0),
                    "comment": row.get("评论数", 0),
                    "share": row.get("分享数", 0),
                    "collect": row.get("收藏数", 0),
                    "is_ad": row.get("是否投流", ""),
                    "aigc": row.get("是否AIGC", ""),
                    "quality": row.get("视频质量得分", 0),
                    "major": row.get("视频大类目", ""),
                    "minor": row.get("视频小类目", ""),
                    "attachedProductIds": product_ids,
                    "productids": product_ids,
                    "categories_summary": row.get("商品类目汇总", ""),
                    "category_paths": row.get("商品类目路径汇总", ""),
                    "product_name_summary": row.get("商品名称汇总", ""),
                    "product_name_translation_summary": row.get("商品名称翻译汇总", ""),
                    "product_images_summary": row.get("商品图片链接汇总", ""),
                    "product_links_summary": row.get("商品链接汇总", ""),
                    "seller_ids_summary": row.get("卖家ID汇总", ""),
                    "sku_counts_summary": row.get("SKU数量汇总", ""),
                    "shop_names_summary": row.get("商品店铺汇总", ""),
                    "ratings_summary": row.get("商品评分汇总", ""),
                    "yesterday_sales_summary": row.get("商品昨日销量汇总", ""),
                    "product_info_status_summary": row.get("商品信息抓取状态汇总", ""),
                    "product_info_error_summary": row.get("商品信息抓取错误汇总", ""),
                    "productDetails": product_details,
                    "raw": row,
                }
            )

    adapted = dict(result)
    adapted["author"] = adapted_author
    adapted["videos"] = adapted_videos
    adapted["legacy_error"] = result.get("错误信息", "")
    return adapted


def normalize_account(result: Dict[str, Any], fallback_handle: str, country: str) -> Dict[str, Any]:
    author = find_author_payload(result)
    homepage_url = (
        value_by_key_fragments(author, "homepage", "主页", "主頁", "涓婚", "富椤", default="")
        or first_string_containing(author, "tiktok.com/@")
        or f"https://www.tiktok.com/@{fallback_handle}"
    )
    username = (
        value_by_key_fragments(author, "username", "uniqueid", "账号", "賬號", "璐﹀彿", "处鍙", default="")
        or parse_handle_from_url(homepage_url)
        or fallback_handle
    )
    sec_uid = value_by_key_fragments(author, "secuid", "sec_uid", "卻ecuid", default="")
    account_id = value_by_key_fragments(author, "uid", "唯一", "缂栧彿", "编号", default="")
    if not account_id or str(account_id) == str(sec_uid):
        numeric_values = [
            str(value)
            for value in author.values()
            if isinstance(value, (str, int)) and re.fullmatch(r"\d{5,}", str(value))
        ]
        account_id = numeric_values[0] if numeric_values else username

    followers = as_int(
        value_by_key_fragments(author, "followers", "follower", "粉丝", "粉絲", "矇涓濇暟", default=0)
    )
    total_videos = as_int(
        value_by_key_fragments(author, "videocount", "总视频", "總視頻", "€昏", "video", default=0)
    )

    return {
        "id": scoped_entity_id(account_id or username, country),
        "source_id": str(account_id or username),
        "sec_uid": str(sec_uid or ""),
        "username": str(username or fallback_handle),
        "nickname": str(value_by_key_fragments(author, "nickname", "昵称", "暱稱", "樀绉", default=username) or username),
        "signature": str(value_by_key_fragments(author, "signature", "签名", "簡介", "简介", "鍚", default="") or ""),
        "estimated_register_time": str(
            value_by_key_fragments(author, "register", "注册", "註冊", "娉ㄥ唽", "推算", default="") or ""
        ),
        "followers": followers,
        "following_count": as_int(
            value_by_key_fragments(author, "following", "关注", "關注", "叧娉", default=0)
        ),
        "total_likes": as_int(
            value_by_key_fragments(author, "likes", "heart", "获赞", "獲讚", "幏璧", default=0)
        ),
        "total_videos": total_videos,
        "homepage_url": str(homepage_url or f"https://www.tiktok.com/@{username}"),
        "avatar": str(value_by_key_fragments(author, "avatar", default="") or ""),
        "has_showcase": False,
        "risk_level": "LOW",
        "country": normalize_country(country),
        "status": "ACTIVE",
        "raw_json": author,
    }


def normalize_video(video: Dict[str, Any], account_id: str, username: str, country: str) -> Dict[str, Any]:
    video_url = (
        value_by_key_fragments(video, "url", "视频链接", "視頻鏈接", "閾炬帴", default="")
        or first_string_containing(video, "/video/")
    )
    video_id = (
        value_by_key_fragments(video, "video_id", "视频编号", "視頻編號", "瑙嗛缂栧彿", default="")
        or parse_video_id_from_url(video_url)
    )
    if not video_id:
        text = json_dumps(video)
        match = re.search(r"\b\d{10,}\b", text)
        video_id = match.group(0) if match else uuid.uuid4().hex

    product_ids = parse_product_ids(
        value_by_key_fragments(
            video,
            "attachedproductids",
            "productids",
            "pid",
            "商品编号",
            "甯﹁揣鍟嗗搧缂栧彿",
            default="",
        )
    )
    product_details = extract_product_details(video)
    for detail in product_details:
        product_ids.extend(parse_product_ids(detail))
    product_ids = list(dict.fromkeys(product_ids))

    title = str(
        value_by_key_fragments(video, "title", "desc", "视频文案", "視頻文案", "鏂囨", default="")
        or ""
    )
    hashtags = re.findall(r"#([\w\u4e00-\u9fff-]+)", title)
    lifecycle = video_lifecycle_for_publish_date(value_by_key_fragments(video, "publish", "create", default=""))

    return {
        "id": scoped_entity_id(video_id, country),
        "source_id": str(video_id),
        "account_id": account_id,
        "product_id": scoped_entity_id(product_ids[0], country) if product_ids else "",
        "title": title,
        "url": str(video_url or f"https://www.tiktok.com/@{username}/video/{video_id}"),
        "cover_url": str(
            value_by_key_fragments(video, "cover", "封面", "灏侀潰", default="")
            or ""
        ),
        "duration": as_int(
            value_by_key_fragments(video, "duration", "时长", "時長", "鏃堕暱", default=0)
        ),
        "publish_date": str(
            value_by_key_fragments(video, "publish", "发布日期", "發布日期", "create", "鍙戝竷", default="")
            or ""
        ),
        "play_count": as_int(
            value_by_key_fragments(video, "playcount", "播放", "播放量", "鎾", default=0)
        ),
        "digg_count": as_int(
            value_by_key_fragments(video, "digg", "点赞", "點讚", "鐐硅禐", default=0)
        ),
        "comment_count": as_int(
            value_by_key_fragments(video, "comment", "评论", "評論", "璇勮", default=0)
        ),
        "share_count": as_int(
            value_by_key_fragments(video, "share", "分享", "鍒嗕韩", default=0)
        ),
        "collect_count": as_int(
            value_by_key_fragments(video, "collect", "收藏", "鏀惰棌", default=0)
        ),
        "is_ad": truthy(
            value_by_key_fragments(video, "isad", "is_ad", "投流", "广告", "廣告", "鎶曟祦", default=False)
        ),
        "quality_score": as_float(
            value_by_key_fragments(video, "vqscore", "quality", "质量", "質量", "璐ㄩ噺", default=0)
        ),
        "video_major_category": str(
            value_by_key_fragments(video, "major", "大类", "大類", "澶х被", default="")
            or ""
        ),
        "video_minor_category": str(
            value_by_key_fragments(video, "minor", "小类", "小類", "灏忕被", default="")
            or ""
        ),
        "attached_product_ids": product_ids,
        "product_categories_summary": str(
            value_by_key_fragments(video, "categories_summary", "商品类目汇总", "鍟嗗搧绫荤洰姹囨", default="")
            or ""
        ),
        "product_category_paths_summary": str(
            value_by_key_fragments(video, "category_paths", "完整类目", "类目路径", "鍟嗗搧绫荤洰璺", default="")
            or ""
        ),
        "product_details": product_details,
        "is_ai_generated": truthy(
            value_by_key_fragments(video, "aigc", "ai", "AIGC", "是否AIGC", default=False)
        ),
        "tags": hashtags,
        "video_age_day": lifecycle["video_age_day"],
        "video_lifecycle_type": lifecycle["video_lifecycle_type"],
        "country": normalize_country(country),
        "raw_json": video,
    }


def heat_level_from_views(views: int) -> str:
    if views >= 250_000:
        return "S"
    if views >= 100_000:
        return "A"
    if views >= 30_000:
        return "B"
    return "C"


def upsert_account(conn: sqlite3.Connection, account: Dict[str, Any]) -> None:
    timestamp = now_iso()
    conn.execute(
        """
        INSERT INTO accounts (
            id, sec_uid, username, nickname, signature, estimated_register_time,
            followers, following_count, total_likes, total_videos, homepage_url,
            avatar, has_showcase, risk_level, ai_content_ratio, real_content_ratio,
            ad_video_ratio, country, last_updated, status, raw_json, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            sec_uid=excluded.sec_uid,
            username=excluded.username,
            nickname=excluded.nickname,
            signature=excluded.signature,
            estimated_register_time=excluded.estimated_register_time,
            followers=excluded.followers,
            following_count=excluded.following_count,
            total_likes=excluded.total_likes,
            total_videos=excluded.total_videos,
            homepage_url=excluded.homepage_url,
            avatar=excluded.avatar,
            has_showcase=excluded.has_showcase,
            country=COALESCE(NULLIF(excluded.country, ''), accounts.country),
            last_updated=excluded.last_updated,
            status=excluded.status,
            raw_json=excluded.raw_json,
            updated_at=excluded.updated_at
        """,
        (
            account["id"],
            account["sec_uid"],
            account["username"],
            account["nickname"],
            account["signature"],
            account["estimated_register_time"],
            account["followers"],
            account["following_count"],
            account["total_likes"],
            account["total_videos"],
            account["homepage_url"],
            account["avatar"],
            int(account["has_showcase"]),
            account["risk_level"],
            0,
            1,
            0,
            account["country"],
            timestamp,
            account["status"],
            json_dumps(account["raw_json"]),
            timestamp,
            timestamp,
        ),
    )
    conn.execute(
        """
        INSERT INTO account_snapshots (
            account_id, snapshot_date, followers, following_count,
            total_likes, total_videos, raw_json, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(account_id, snapshot_date) DO UPDATE SET
            followers=excluded.followers,
            following_count=excluded.following_count,
            total_likes=excluded.total_likes,
            total_videos=excluded.total_videos,
            raw_json=excluded.raw_json
        """,
        (
            account["id"],
            today_str(),
            account["followers"],
            account["following_count"],
            account["total_likes"],
            account["total_videos"],
            json_dumps(account["raw_json"]),
            timestamp,
        ),
    )


def upsert_video(conn: sqlite3.Connection, video: Dict[str, Any]) -> None:
    timestamp = now_iso()
    existing = conn.execute("SELECT first_seen_at FROM videos WHERE id = ?", (video["id"],)).fetchone()
    first_seen_at = existing["first_seen_at"] if existing else timestamp
    conn.execute(
        """
        INSERT INTO videos (
            id, account_id, product_id, title, url, cover_url, duration,
            publish_date, play_count, digg_count, comment_count, share_count,
            collect_count, is_ad, quality_score, video_major_category,
            video_minor_category, attached_product_ids, product_categories_summary,
            product_category_paths_summary, product_details, is_ai_generated,
            tags, status, views_3d_growth, views_7d_growth, video_age_day,
            video_lifecycle_type, country,
            first_seen_at, last_seen_at, raw_json, created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            account_id=excluded.account_id,
            product_id=excluded.product_id,
            title=excluded.title,
            url=excluded.url,
            cover_url=excluded.cover_url,
            duration=excluded.duration,
            publish_date=excluded.publish_date,
            play_count=excluded.play_count,
            digg_count=excluded.digg_count,
            comment_count=excluded.comment_count,
            share_count=excluded.share_count,
            collect_count=excluded.collect_count,
            is_ad=excluded.is_ad,
            quality_score=excluded.quality_score,
            video_major_category=excluded.video_major_category,
            video_minor_category=excluded.video_minor_category,
            attached_product_ids=excluded.attached_product_ids,
            product_categories_summary=excluded.product_categories_summary,
            product_category_paths_summary=excluded.product_category_paths_summary,
            product_details=excluded.product_details,
            is_ai_generated=excluded.is_ai_generated,
            tags=excluded.tags,
            video_age_day=excluded.video_age_day,
            video_lifecycle_type=excluded.video_lifecycle_type,
            country=COALESCE(NULLIF(excluded.country, ''), videos.country),
            last_seen_at=excluded.last_seen_at,
            raw_json=excluded.raw_json,
            updated_at=excluded.updated_at
        """,
        (
            video["id"],
            video["account_id"],
            video["product_id"],
            video["title"],
            video["url"],
            video["cover_url"],
            video["duration"],
            video["publish_date"],
            video["play_count"],
            video["digg_count"],
            video["comment_count"],
            video["share_count"],
            video["collect_count"],
            int(video["is_ad"]),
            video["quality_score"],
            video["video_major_category"],
            video["video_minor_category"],
            json_dumps(video["attached_product_ids"]),
            video["product_categories_summary"],
            video["product_category_paths_summary"],
            json_dumps(video["product_details"]),
            int(video["is_ai_generated"]),
            json_dumps(video["tags"]),
            "NORMAL",
            0,
            0,
            video["video_age_day"],
            video["video_lifecycle_type"],
            video["country"],
            first_seen_at,
            timestamp,
            json_dumps(video["raw_json"]),
            timestamp,
            timestamp,
        ),
    )
    conn.execute(
        """
        INSERT INTO video_snapshots (
            video_id, snapshot_date, play_count, digg_count, comment_count,
            share_count, collect_count, raw_json, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(video_id, snapshot_date) DO UPDATE SET
            play_count=excluded.play_count,
            digg_count=excluded.digg_count,
            comment_count=excluded.comment_count,
            share_count=excluded.share_count,
            collect_count=excluded.collect_count,
            raw_json=excluded.raw_json
        """,
        (
            video["id"],
            today_str(),
            video["play_count"],
            video["digg_count"],
            video["comment_count"],
            video["share_count"],
            video["collect_count"],
            json_dumps(video["raw_json"]),
            timestamp,
        ),
    )


def upsert_products_from_video(conn: sqlite3.Connection, video: Dict[str, Any]) -> None:
    timestamp = now_iso()
    product_ids = video["attached_product_ids"]
    details = video["product_details"] if isinstance(video["product_details"], list) else []
    detail_by_id: Dict[str, Dict[str, Any]] = {}
    for detail in details:
        for product_id in parse_product_ids(detail):
            detail_by_id.setdefault(product_id, detail)

    for product_id in product_ids:
        internal_product_id = scoped_entity_id(product_id, video["country"])
        conn.execute(
            f"""
            INSERT OR IGNORE INTO video_products (video_id, product_id, created_at)
            VALUES (?, ?, ?)
            """,
            (video["id"], internal_product_id, timestamp),
        )
        detail = detail_by_id.get(product_id, {})
        name = str(
            detail.get("name")
            or detail.get("title")
            or detail.get("商品名称翻译")
            or detail.get("商品名称")
            or value_by_key_fragments(detail, "商品名", "鍟嗗搧鍚", default="")
            or f"PID {product_id}"
        )
        category_path = str(
            detail.get("category_path")
            or detail.get("category")
            or detail.get("类目路径")
            or detail.get("商品类目路径")
            or value_by_key_fragments(detail, "类目", "類目", "绫荤洰", default="")
            or video["product_category_paths_summary"]
        )
        categories = [part.strip() for part in re.split(r">|/|｜|\|", category_path) if part.strip()]
        total_views = as_int(video["play_count"])
        image_url = str(detail.get("image_url") or detail.get("商品图片链接") or value_by_key_fragments(detail, "图片", "圖片", "鍥剧墖", default="") or "")
        seller_id = str(detail.get("seller_id") or detail.get("卖家ID") or value_by_key_fragments(detail, "seller", "卖家", "賣家", "鍗栧", default="") or "")
        sku_count = str(detail.get("sku_count") or detail.get("SKU数量") or value_by_key_fragments(detail, "sku", "SKU", default="") or "")
        product_url = str(detail.get("product_url") or detail.get("url") or detail.get("商品链接") or "")
        shop_name = str(detail.get("shop_name") or detail.get("商品店铺") or detail.get("store") or "")
        rating = str(detail.get("rating") or detail.get("商品评分") or "")
        yesterday_sales = str(detail.get("yesterday_sales") or detail.get("商品昨日销量") or "")
        info_status = str(detail.get("info_status") or detail.get("商品信息抓取状态") or "")
        info_error = str(detail.get("info_error") or detail.get("商品信息抓取错误") or "")
        conn.execute(
            """
            INSERT INTO products (
                id, name, category1, category2, category3, price, heat_level,
                total_sales, growth_rate_3d, growth_rate_7d, video_count,
                account_coverage, image_url, seller_id, sku_count, product_url,
                shop_name, rating, yesterday_sales, info_status, info_error, country,
                first_seen_at, last_seen_at, raw_json, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name=CASE WHEN excluded.name <> '' THEN excluded.name ELSE products.name END,
                category1=CASE WHEN excluded.category1 <> '' THEN excluded.category1 ELSE products.category1 END,
                category2=CASE WHEN excluded.category2 <> '' THEN excluded.category2 ELSE products.category2 END,
                category3=CASE WHEN excluded.category3 <> '' THEN excluded.category3 ELSE products.category3 END,
                price=CASE WHEN excluded.price > 0 THEN excluded.price ELSE products.price END,
                heat_level=excluded.heat_level,
                video_count=(
                    SELECT COUNT(*)
                    FROM video_products vp
                    JOIN videos v ON v.id = vp.video_id
                    WHERE vp.product_id = products.id
                      AND (excluded.country = '' OR v.country = excluded.country)
                ),
                account_coverage=(
                    SELECT COUNT(DISTINCT v.account_id)
                    FROM video_products vp
                    JOIN videos v ON v.id = vp.video_id
                    WHERE vp.product_id = products.id
                      AND (excluded.country = '' OR v.country = excluded.country)
                ),
                image_url=CASE WHEN excluded.image_url <> '' THEN excluded.image_url ELSE products.image_url END,
                seller_id=CASE WHEN excluded.seller_id <> '' THEN excluded.seller_id ELSE products.seller_id END,
                sku_count=CASE WHEN excluded.sku_count <> '' THEN excluded.sku_count ELSE products.sku_count END,
                product_url=CASE WHEN excluded.product_url <> '' THEN excluded.product_url ELSE products.product_url END,
                shop_name=CASE WHEN excluded.shop_name <> '' THEN excluded.shop_name ELSE products.shop_name END,
                rating=CASE WHEN excluded.rating <> '' THEN excluded.rating ELSE products.rating END,
                yesterday_sales=CASE WHEN excluded.yesterday_sales <> '' THEN excluded.yesterday_sales ELSE products.yesterday_sales END,
                info_status=CASE WHEN excluded.info_status <> '' THEN excluded.info_status ELSE products.info_status END,
                info_error=CASE WHEN excluded.info_error <> '' THEN excluded.info_error ELSE products.info_error END,
                country=COALESCE(NULLIF(excluded.country, ''), products.country),
                last_seen_at=excluded.last_seen_at,
                raw_json=excluded.raw_json,
                updated_at=excluded.updated_at
            """,
            (
                internal_product_id,
                name,
                categories[0] if len(categories) > 0 else "",
                categories[1] if len(categories) > 1 else "",
                categories[2] if len(categories) > 2 else "",
                as_float(value_by_key_fragments(detail, "price", "价格", "價格", default=0)),
                heat_level_from_views(total_views),
                0,
                0,
                0,
                image_url,
                seller_id,
                sku_count,
                product_url,
                shop_name,
                rating,
                yesterday_sales,
                info_status,
                info_error,
                video["country"],
                timestamp,
                timestamp,
                json_dumps(detail),
                timestamp,
                timestamp,
            ),
        )


def recalculate_account_ratios(conn: sqlite3.Connection, account_id: str) -> None:
    row = conn.execute(
        """
        SELECT
            COUNT(*) AS total,
            SUM(CASE WHEN is_ad = 1 THEN 1 ELSE 0 END) AS ad_total,
            SUM(CASE WHEN is_ai_generated = 1 THEN 1 ELSE 0 END) AS ai_total
        FROM videos
        WHERE account_id = ?
        """,
        (account_id,),
    ).fetchone()
    total = row["total"] or 0
    ad_ratio = (row["ad_total"] or 0) / total if total else 0
    ai_ratio = (row["ai_total"] or 0) / total if total else 0
    conn.execute(
        """
        UPDATE accounts
        SET ad_video_ratio = ?, ai_content_ratio = ?, real_content_ratio = ?, updated_at = ?
        WHERE id = ?
        """,
        (ad_ratio, ai_ratio, 1 - ai_ratio, now_iso(), account_id),
    )


def store_scrape_result(conn: sqlite3.Connection, result: Dict[str, Any], fallback_handle: str, country: str) -> int:
    result = adapt_legacy_scrape_result(result, fallback_handle)
    account = normalize_account(result, fallback_handle, country)
    upsert_account(conn, account)

    videos = find_video_payloads(result)
    stored_videos = 0
    for video_payload in videos:
        video = normalize_video(video_payload, account["id"], account["username"], country)
        upsert_video(conn, video)
        upsert_products_from_video(conn, video)
        stored_videos += 1
    recalculate_account_ratios(conn, account["id"])
    return stored_videos


def backfill_video_lifecycle(conn: sqlite3.Connection) -> None:
    rows = conn.execute(
        """
        SELECT id, publish_date
        FROM videos
        WHERE COALESCE(video_lifecycle_type, '') = ''
           OR video_age_day IS NULL
        """
    ).fetchall()
    for row in rows:
        lifecycle = video_lifecycle_for_publish_date(row["publish_date"])
        conn.execute(
            "UPDATE videos SET video_age_day = ?, video_lifecycle_type = ? WHERE id = ?",
            (lifecycle["video_age_day"], lifecycle["video_lifecycle_type"], row["id"]),
        )


def parse_handles(value: Any) -> List[str]:
    if isinstance(value, list):
        raw_items: List[Any] = []
        for item in value:
            if isinstance(item, dict):
                raw_items.extend(
                    value
                    for value in (
                        item.get("username"),
                        item.get("handle"),
                        item.get("account"),
                        item.get("url"),
                        item.get("homepageUrl"),
                    )
                    if value
                )
            else:
                raw_items.append(item)
        raw = "\n".join(str(item) for item in raw_items)
    else:
        raw = str(value or "")
    handles: List[str] = []
    raw = raw.replace("\u3000", " ")
    for handle in re.findall(r"(?:https?://)?(?:www\.)?tiktok\.com/@([A-Za-z0-9._-]+)", raw, flags=re.IGNORECASE):
        if handle not in handles:
            handles.append(handle)
    without_urls = re.sub(r"(?:https?://)?(?:www\.)?tiktok\.com/@[A-Za-z0-9._-]+(?:[/?#][^\s,;，；]*)?", " ", raw, flags=re.IGNORECASE)
    for part in re.split(r"[\n\r,;，；\t |]+", without_urls):
        handle = clean_tiktok_handle(part)
        if handle and handle not in handles:
            handles.append(handle)
    return handles


def find_values_by_key(value: Any, target_key: str) -> Iterable[Any]:
    if isinstance(value, dict):
        for key, child in value.items():
            if str(key) == target_key:
                yield child
            yield from find_values_by_key(child, target_key)
    elif isinstance(value, list):
        for child in value:
            yield from find_values_by_key(child, target_key)


def load_json_script(html: str, script_id: str) -> Optional[Any]:
    pattern = rf"<script[^>]+id=[\"']{re.escape(script_id)}[\"'][^>]*>(.*?)</script>"
    match = re.search(pattern, html, flags=re.IGNORECASE | re.DOTALL)
    if not match:
        return None
    payload = unescape(match.group(1)).strip()
    if not payload:
        return None
    try:
        return json.loads(payload)
    except json.JSONDecodeError:
        return None


def fetch_tiktok_profile_html(handle: str) -> str:
    url = f"https://www.tiktok.com/@{handle}"
    headers = {
        "accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "accept-language": "en-US,en;q=0.9",
        "cache-control": "no-cache",
        "pragma": "no-cache",
        "referer": "https://www.tiktok.com/",
        "user-agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
    }
    try:
        from curl_cffi import requests as curl_requests

        response = curl_requests.get(url, headers=headers, timeout=25, impersonate="chrome124")
        status_code = getattr(response, "status_code", 0)
        if status_code >= 400:
            raise RuntimeError(f"TikTok returned HTTP {status_code}")
        return str(response.text or "")
    except Exception as first_error:
        try:
            import requests

            response = requests.get(url, headers=headers, timeout=25)
            if response.status_code >= 400:
                raise RuntimeError(f"TikTok returned HTTP {response.status_code}")
            return response.text
        except Exception as second_error:
            raise RuntimeError(f"无法请求 TikTok 主页: {first_error}; fallback: {second_error}") from second_error


def coalesce(*values: Any, default: Any = "") -> Any:
    for value in values:
        if value not in (None, ""):
            return value
    return default


def profile_user_matches(user: Dict[str, Any], handle: str) -> bool:
    unique_id = clean_tiktok_handle(coalesce(user.get("uniqueId"), user.get("unique_id"), user.get("username")))
    return bool(unique_id) and unique_id.lower() == handle.lower()


def normalize_tiktok_author_payload(user: Dict[str, Any], stats: Dict[str, Any], handle: str) -> Dict[str, Any]:
    unique_id = coalesce(user.get("uniqueId"), user.get("unique_id"), user.get("username"), default=handle)
    account_id = coalesce(user.get("id"), user.get("uid"), user.get("userId"), default=unique_id)
    return {
        "uid": account_id,
        "secUid": coalesce(user.get("secUid"), user.get("sec_uid")),
        "uniqueId": unique_id,
        "username": unique_id,
        "nickname": coalesce(user.get("nickname"), user.get("nickName"), default=unique_id),
        "signature": coalesce(user.get("signature"), user.get("bioLink", {}).get("link") if isinstance(user.get("bioLink"), dict) else ""),
        "createTime": timestamp_to_iso(user.get("createTime")),
        "register": timestamp_to_iso(user.get("createTime")),
        "followerCount": coalesce(stats.get("followerCount"), stats.get("followers"), default=0),
        "followingCount": coalesce(stats.get("followingCount"), stats.get("following"), default=0),
        "heartCount": coalesce(stats.get("heartCount"), stats.get("diggCount"), stats.get("likes"), default=0),
        "videoCount": coalesce(stats.get("videoCount"), stats.get("videos"), default=0),
        "homepage": f"https://www.tiktok.com/@{unique_id}",
        "avatar": coalesce(user.get("avatarLarger"), user.get("avatarMedium"), user.get("avatarThumb")),
    }


def extract_tiktok_author(data: Any, handle: str) -> Dict[str, Any]:
    for module in find_values_by_key(data, "UserModule"):
        if not isinstance(module, dict):
            continue
        users = module.get("users")
        stats_by_id = module.get("stats")
        if not isinstance(users, dict):
            continue
        for user in users.values():
            if isinstance(user, dict) and profile_user_matches(user, handle):
                stats = {}
                if isinstance(stats_by_id, dict):
                    stats = stats_by_id.get(str(user.get("id")), {}) or stats_by_id.get(str(user.get("uniqueId")), {}) or {}
                return normalize_tiktok_author_payload(user, stats if isinstance(stats, dict) else {}, handle)

    for candidate in iter_nested_dicts(data):
        user_info = candidate.get("userInfo")
        if isinstance(user_info, dict):
            user = user_info.get("user")
            stats = user_info.get("stats")
            if isinstance(user, dict) and profile_user_matches(user, handle):
                return normalize_tiktok_author_payload(user, stats if isinstance(stats, dict) else {}, handle)

        user = candidate.get("user")
        stats = candidate.get("stats")
        if isinstance(user, dict) and profile_user_matches(user, handle):
            return normalize_tiktok_author_payload(user, stats if isinstance(stats, dict) else {}, handle)

    return {}


def timestamp_to_date(value: Any) -> str:
    try:
        number = float(str(value))
    except Exception:
        return ""
    if number > 10_000_000_000:
        number = number / 1000
    try:
        return datetime.fromtimestamp(number).date().isoformat()
    except Exception:
        return ""


def timestamp_to_iso(value: Any) -> str:
    try:
        number = float(str(value))
    except Exception:
        return ""
    if number > 10_000_000_000:
        number = number / 1000
    try:
        return datetime.fromtimestamp(number).date().isoformat()
    except Exception:
        return ""


def tiktok_item_to_video_payload(item: Dict[str, Any], handle: str) -> Dict[str, Any]:
    item_id = str(coalesce(item.get("id"), item.get("itemId"), item.get("aweme_id"), default=""))
    stats = item.get("stats") if isinstance(item.get("stats"), dict) else {}
    stats_v2 = item.get("statsV2") if isinstance(item.get("statsV2"), dict) else {}
    video = item.get("video") if isinstance(item.get("video"), dict) else {}
    cover = coalesce(
        video.get("cover"),
        video.get("originCover"),
        video.get("dynamicCover"),
        item.get("cover"),
    )
    product_details: List[Dict[str, Any]] = []
    for key in ("anchors", "products", "productDetails"):
        value = item.get(key)
        if isinstance(value, list):
            product_details.extend(detail for detail in value if isinstance(detail, dict))
        elif isinstance(value, dict):
            product_details.append(value)
    product_ids: List[str] = []
    for detail in product_details:
        product_ids.extend(parse_product_ids(detail))
    product_ids = list(dict.fromkeys(product_ids))
    return {
        "video_id": item_id,
        "url": f"https://www.tiktok.com/@{handle}/video/{item_id}" if item_id else "",
        "title": coalesce(item.get("desc"), item.get("title")),
        "cover": cover,
        "duration": coalesce(video.get("duration"), item.get("duration"), default=0),
        "publish": timestamp_to_date(coalesce(item.get("createTime"), item.get("create_time"))),
        "playcount": coalesce(stats.get("playCount"), stats_v2.get("playCount"), default=0),
        "digg": coalesce(stats.get("diggCount"), stats_v2.get("diggCount"), default=0),
        "comment": coalesce(stats.get("commentCount"), stats_v2.get("commentCount"), default=0),
        "share": coalesce(stats.get("shareCount"), stats_v2.get("shareCount"), default=0),
        "collect": coalesce(stats.get("collectCount"), stats_v2.get("collectCount"), default=0),
        "attachedProductIds": product_ids,
        "productDetails": product_details,
        "raw": item,
    }


def looks_like_tiktok_item(value: Any) -> bool:
    if not isinstance(value, dict):
        return False
    has_id = value.get("id") or value.get("itemId") or value.get("aweme_id")
    return bool(has_id and ("desc" in value or "stats" in value or "video" in value))


def extract_tiktok_items(data: Any, handle: str, limit: int) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    seen: set[str] = set()

    def add_item(item: Any) -> None:
        if not looks_like_tiktok_item(item):
            return
        payload = tiktok_item_to_video_payload(item, handle)
        item_id = payload["video_id"]
        if item_id and item_id not in seen:
            seen.add(item_id)
            items.append(payload)

    for module in find_values_by_key(data, "ItemModule"):
        if isinstance(module, dict):
            for item in module.values():
                add_item(item)

    for key in ("itemList", "items", "list"):
        for value in find_values_by_key(data, key):
            if isinstance(value, list):
                for item in value:
                    add_item(item)
            elif isinstance(value, dict):
                for item in value.values():
                    add_item(item)

    for candidate in iter_nested_dicts(data):
        add_item(candidate)

    return items[:limit]


def extract_tiktok_items_from_html(html: str, handle: str, limit: int) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    seen: set[str] = set()
    for match in re.finditer(rf"/@{re.escape(handle)}/video/(\d+)", html, flags=re.IGNORECASE):
        video_id = match.group(1)
        if video_id in seen:
            continue
        seen.add(video_id)
        items.append(
            {
                "video_id": video_id,
                "url": f"https://www.tiktok.com/@{handle}/video/{video_id}",
                "title": "",
                "publish": "",
                "playcount": 0,
                "digg": 0,
                "comment": 0,
                "share": 0,
                "collect": 0,
                "attachedProductIds": [],
                "productDetails": [],
                "raw": {"source": "html_video_link"},
            }
        )
        if len(items) >= limit:
            break
    return items


def fetch_tiktok_post_items(author: Dict[str, Any], handle: str, limit: int) -> List[Dict[str, Any]]:
    sec_uid = str(author.get("secUid") or author.get("sec_uid") or "")
    user_id = str(author.get("uid") or author.get("id") or "")
    if not sec_uid:
        return []

    params = {
        "aid": "1988",
        "app_language": "en",
        "app_name": "tiktok_web",
        "browser_language": "en-US",
        "browser_name": "Mozilla",
        "browser_online": "true",
        "browser_platform": "Win32",
        "browser_version": "5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "channel": "tiktok_web",
        "cookie_enabled": "true",
        "count": str(min(max(limit, 1), 35)),
        "cursor": "0",
        "device_platform": "web_pc",
        "focus_state": "true",
        "from_page": "user",
        "history_len": "2",
        "is_fullscreen": "false",
        "is_page_visible": "true",
        "language": "en",
        "os": "windows",
        "referer": "",
        "region": "US",
        "screen_height": "1080",
        "screen_width": "1920",
        "secUid": sec_uid,
        "tz_name": "America/New_York",
        "webcast_language": "en",
    }
    if user_id:
        params["userId"] = user_id

    headers = {
        "accept": "application/json, text/plain, */*",
        "accept-language": "en-US,en;q=0.9",
        "referer": f"https://www.tiktok.com/@{handle}",
        "user-agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
    }
    url = "https://www.tiktok.com/api/post/item_list/"
    try:
        from curl_cffi import requests as curl_requests

        response = curl_requests.get(url, params=params, headers=headers, timeout=18, impersonate="chrome124")
        if getattr(response, "status_code", 0) >= 400:
            raise RuntimeError(f"post list HTTP {response.status_code}")
        payload = response.json()
    except Exception as first_error:
        try:
            import requests

            response = requests.get(url, params=params, headers=headers, timeout=18)
            if response.status_code >= 400:
                raise RuntimeError(f"post list HTTP {response.status_code}")
            payload = response.json()
        except Exception as second_error:
            raise RuntimeError(f"视频列表接口不可用: {first_error}; fallback: {second_error}") from second_error

    raw_items = payload.get("itemList") or payload.get("item_list") or payload.get("items") or []
    if not isinstance(raw_items, list):
        return []
    return [tiktok_item_to_video_payload(item, handle) for item in raw_items if isinstance(item, dict)][:limit]


def scrape_profile_builtin(handle: str, video_limit: int, include_raw: bool = False) -> Dict[str, Any]:
    html = fetch_tiktok_profile_html(handle)
    if not html or "tiktok" not in html.lower():
        raise RuntimeError("TikTok 主页响应为空或不是有效页面")

    data_sources = [
        data
        for data in (
            load_json_script(html, "SIGI_STATE"),
            load_json_script(html, "__UNIVERSAL_DATA_FOR_REHYDRATION__"),
            load_json_script(html, "__NEXT_DATA__"),
        )
        if data is not None
    ]
    if not data_sources:
        raise RuntimeError("TikTok 页面没有返回可解析的数据，可能被登录或风控页面拦截")

    author: Dict[str, Any] = {}
    videos: List[Dict[str, Any]] = []
    seen_videos: set[str] = set()
    for data in data_sources:
        if not author:
            author = extract_tiktok_author(data, handle)
        for video in extract_tiktok_items(data, handle, video_limit):
            video_id = video["video_id"]
            if video_id and video_id not in seen_videos:
                seen_videos.add(video_id)
                videos.append(video)
    if not videos:
        for video in extract_tiktok_items_from_html(html, handle, video_limit):
            video_id = video["video_id"]
            if video_id and video_id not in seen_videos:
                seen_videos.add(video_id)
                videos.append(video)
    post_list_error = ""
    if not videos and author:
        try:
            for video in fetch_tiktok_post_items(author, handle, video_limit):
                video_id = video["video_id"]
                if video_id and video_id not in seen_videos:
                    seen_videos.add(video_id)
                    videos.append(video)
        except Exception as exc:
            post_list_error = str(exc)

    if not author:
        raise RuntimeError("TikTok 页面已返回，但未找到账号资料，请检查账号是否存在或是否被限制访问")

    result: Dict[str, Any] = {
        "author": author,
        "videos": videos[:video_limit],
        "source": "builtin_tiktok_html",
    }
    if post_list_error:
        result["post_list_error"] = post_list_error
    if include_raw:
        result["raw_html_size"] = len(html)
    return result


def scrape_profiles_builtin(
    handles: List[str],
    video_limit: int,
    include_raw: bool,
    concurrency: int,
) -> List[Dict[str, Any]]:
    max_workers = max(1, min(concurrency, len(handles)))

    def scrape_one(handle: str) -> Dict[str, Any]:
        try:
            return scrape_profile_builtin(handle, video_limit, include_raw)
        except Exception as exc:
            return {
                "__crawl_error__": f"{type(exc).__name__}: {exc}",
                "__handle__": handle,
            }

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        return list(executor.map(scrape_one, handles))


def load_scraper_module() -> Any:
    global _scraper_module
    with _scraper_lock:
        if _scraper_module is not None:
            return _scraper_module
        if not LEGACY_SCRAPER_PATH.exists():
            raise RuntimeError(f"Scraper script not found: {LEGACY_SCRAPER_PATH}")
        spec = importlib.util.spec_from_file_location("legacy_tiktok_scraper", LEGACY_SCRAPER_PATH)
        if spec is None or spec.loader is None:
            raise RuntimeError("Failed to load scraper script")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _scraper_module = module
        return module


def update_job(job_id: str, **fields: Any) -> None:
    if not fields:
        return
    assignments = ", ".join(f"{key} = ?" for key in fields)
    values = list(fields.values())
    values.append(job_id)
    with get_connection() as conn:
        conn.execute(f"UPDATE crawl_jobs SET {assignments} WHERE id = ?", values)


def run_crawl_job(job_id: str, handles: List[str], video_limit: int, product_country: str, concurrency: int, include_raw: bool) -> None:
    print(f"[crawl:{job_id}] started handles={len(handles)} limit={video_limit} country={product_country}", flush=True)
    update_job(job_id, status="running", started_at=now_iso())
    succeeded = 0
    failed = 0
    error_messages: List[str] = []
    try:
        if LEGACY_SCRAPER_PATH.exists():
            scraper = load_scraper_module()
            results = scraper.scrape_profiles(
                handles,
                video_limit=video_limit,
                include_raw=include_raw,
                verbose=False,
                concurrency=concurrency,
                fetch_product_info=True,
                product_country=product_country,
            )
        else:
            print(f"[crawl:{job_id}] legacy scraper missing, using builtin TikTok HTML parser", flush=True)
            results = scrape_profiles_builtin(
                handles,
                video_limit=video_limit,
                include_raw=include_raw,
                concurrency=concurrency,
            )
        with get_connection() as conn:
            for index, result in enumerate(results):
                fallback_handle = handles[index] if index < len(handles) else ""
                try:
                    crawl_error = result.get("__crawl_error__") if isinstance(result, dict) else ""
                    if crawl_error:
                        failed += 1
                        error_messages.append(f"{fallback_handle}: {crawl_error}")
                        continue
                    stored_videos = store_scrape_result(conn, result, fallback_handle, product_country)
                    if find_author_payload(result) and stored_videos == 0:
                        reason = result.get("post_list_error") if isinstance(result, dict) else ""
                        suffix = f"；视频列表接口错误：{reason}" if reason else ""
                        error_messages.append(f"{fallback_handle}: 账号资料已入库，但 TikTok 页面没有返回可解析的视频列表{suffix}")
                    if "错误" in json_dumps(result) or "閿欒" in json_dumps(result):
                        failed += 1
                    else:
                        succeeded += 1
                except Exception as exc:
                    failed += 1
                    error_messages.append(f"{fallback_handle}: {type(exc).__name__}: {exc}")
        status = "failed" if succeeded == 0 and failed else "completed"
        update_job(
            job_id,
            status=status,
            succeeded=succeeded,
            failed=failed,
            error="\n".join(error_messages)[:4000],
            finished_at=now_iso(),
        )
        print(f"[crawl:{job_id}] {status} succeeded={succeeded} failed={failed}", flush=True)
    except Exception as exc:
        print(f"[crawl:{job_id}] failed {type(exc).__name__}: {exc}", flush=True)
        update_job(
            job_id,
            status="failed",
            failed=len(handles),
            error=f"{type(exc).__name__}: {exc}\n{traceback.format_exc()[-3000:]}",
            finished_at=now_iso(),
        )


def account_to_frontend(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": unscoped_entity_id(row["id"]),
        "internalId": row["id"],
        "sourceId": unscoped_entity_id(row["id"]),
        "secUid": row["sec_uid"] or "",
        "username": row["username"],
        "nickname": row["nickname"] or row["username"],
        "signature": row["signature"] or "",
        "estimatedRegisterTime": row["estimated_register_time"] or "",
        "followers": row["followers"] or 0,
        "followingCount": row["following_count"] or 0,
        "totalLikes": row["total_likes"] or 0,
        "totalVideos": row["total_videos"] or 0,
        "homepageUrl": row["homepage_url"] or f"https://www.tiktok.com/@{row['username']}",
        "avatar": row["avatar"] or f"https://api.dicebear.com/7.x/adventurer/svg?seed={row['username']}",
        "hasShowcase": bool(row["has_showcase"]),
        "riskLevel": row["risk_level"] or "LOW",
        "aiContentRatio": row["ai_content_ratio"] or 0,
        "realContentRatio": row["real_content_ratio"] if row["real_content_ratio"] is not None else 1,
        "adVideoRatio": row["ad_video_ratio"] or 0,
        "lastUpdated": row["last_updated"],
        "status": row["status"] or "ACTIVE",
    }


def video_to_frontend(row: sqlite3.Row) -> Dict[str, Any]:
    attached_product_ids = json_loads(row["attached_product_ids"], [])
    tags = json_loads(row["tags"], [])
    return {
        "id": unscoped_entity_id(row["id"]),
        "internalId": row["id"],
        "accountId": unscoped_entity_id(row["account_id"]),
        "internalAccountId": row["account_id"],
        "productId": unscoped_entity_id(row["product_id"]) or (attached_product_ids[0] if attached_product_ids else ""),
        "title": row["title"] or "",
        "url": row["url"] or "",
        "coverUrl": row["cover_url"] or "",
        "duration": row["duration"] or 0,
        "publishDate": row["publish_date"] or "",
        "playCount": row["play_count"] or 0,
        "diggCount": row["digg_count"] or 0,
        "commentCount": row["comment_count"] or 0,
        "shareCount": row["share_count"] or 0,
        "collectCount": row["collect_count"] or 0,
        "isAd": bool(row["is_ad"]),
        "qualityScore": row["quality_score"] or 0,
        "videoMajorCategory": row["video_major_category"] or "",
        "videoMinorCategory": row["video_minor_category"] or "",
        "attachedProductIds": attached_product_ids,
        "productCategoriesSummary": row["product_categories_summary"] or "",
        "productCategoryPathsSummary": row["product_category_paths_summary"] or "",
        "productDetails": row["product_details"] or "[]",
        "views": row["play_count"] or 0,
        "likes": row["digg_count"] or 0,
        "comments": row["comment_count"] or 0,
        "shares": row["share_count"] or 0,
        "publishTime": row["publish_date"] or "",
        "isAiGenerated": bool(row["is_ai_generated"]),
        "tags": tags,
        "status": row["status"] or "NORMAL",
        "views3dGrowth": row["views_3d_growth"] or 0,
        "views7dGrowth": row["views_7d_growth"] or 0,
        "videoAgeDay": row["video_age_day"],
        "videoLifecycleType": row["video_lifecycle_type"] or "",
    }


def product_to_frontend(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "id": unscoped_entity_id(row["id"]),
        "internalId": row["id"],
        "name": row["name"] or f"PID {row['id']}",
        "category1": row["category1"] or "未分类",
        "category2": row["category2"] or "",
        "category3": row["category3"] or "",
        "price": row["price"] or 0,
        "heatLevel": row["heat_level"] or "C",
        "totalSales": row["total_sales"] or 0,
        "growthRate3d": row["growth_rate_3d"] or 0,
        "growthRate7d": row["growth_rate_7d"] or 0,
        "videoCount": row["video_count"] or 0,
        "accountCoverage": row["account_coverage"] or 0,
        "imageUrl": row["image_url"] or "",
        "sellerId": row["seller_id"] or "",
        "skuCount": row["sku_count"] or "",
        "productUrl": row["product_url"] or "",
        "shopName": row["shop_name"] or "",
        "rating": row["rating"] or "",
        "yesterdaySales": row["yesterday_sales"] or "",
        "infoStatus": row["info_status"] or "",
        "infoError": row["info_error"] or "",
    }


def parse_days(date_range: str) -> int:
    if date_range in {"7", "14", "30"}:
        return int(date_range)
    if date_range.startswith("custom:"):
        try:
            start_text, end_text = date_range.split(":", 1)[1].split(",", 1)
            start = datetime.fromisoformat(start_text).date()
            end = datetime.fromisoformat(end_text).date()
            return max(1, min(366, (end - start).days + 1))
        except Exception:
            return 14
    return 14


def parse_date_text(value: Any) -> Optional[date]:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
    except Exception:
        pass
    try:
        return datetime.strptime(text[:10], "%Y-%m-%d").date()
    except Exception:
        return None


def video_lifecycle_for_publish_date(publish_date: Any, stat_date: Optional[str] = None) -> Dict[str, Any]:
    publish = parse_date_text(publish_date)
    if not publish:
        return {"video_age_day": None, "video_lifecycle_type": ""}
    base = parse_date_text(stat_date) or datetime.now().date()
    age = (base - publish).days
    if age < 0:
        age = 0
    if age == 0:
        lifecycle = "TODAY_PUBLISHED"
    elif 1 <= age <= 3:
        lifecycle = "PUSH_PERIOD"
    elif 4 <= age <= 15:
        lifecycle = "MATURE_EXISTING"
    else:
        lifecycle = "OUT_OF_TRACKING_WINDOW"
    return {"video_age_day": age, "video_lifecycle_type": lifecycle}


@app.get("/api/health")
def health() -> Dict[str, Any]:
    return {"ok": True, "database": str(DATABASE_PATH), "time": now_iso()}


@app.get("/api/accounts")
def list_accounts(country: str = "") -> List[Dict[str, Any]]:
    sql = "SELECT * FROM accounts"
    params: List[Any] = []
    if country:
        sql += " WHERE country = ?"
        params.append(country.upper())
    sql += " ORDER BY followers DESC, updated_at DESC LIMIT 5000"
    with get_connection() as conn:
        return [account_to_frontend(row) for row in conn.execute(sql, params).fetchall()]


@app.get("/api/videos")
def list_videos(country: str = "", limit: int = Query(5000, ge=1, le=20000)) -> List[Dict[str, Any]]:
    sql = "SELECT * FROM videos"
    params: List[Any] = []
    if country:
        sql += " WHERE country = ?"
        params.append(country.upper())
    sql += " ORDER BY publish_date DESC, play_count DESC LIMIT ?"
    params.append(limit)
    with get_connection() as conn:
        return [video_to_frontend(row) for row in conn.execute(sql, params).fetchall()]


@app.get("/api/products")
def list_products(country: str = "") -> List[Dict[str, Any]]:
    sql = "SELECT * FROM products"
    params: List[Any] = []
    if country:
        sql += " WHERE country = ?"
        params.append(country.upper())
    sql += " ORDER BY video_count DESC, account_coverage DESC, updated_at DESC LIMIT 5000"
    with get_connection() as conn:
        return [product_to_frontend(row) for row in conn.execute(sql, params).fetchall()]


@app.get("/api/categories")
def list_categories(country: str = "") -> List[Dict[str, Any]]:
    country = normalize_country(country)
    with get_connection() as conn:
        rows = conn.execute(
            f"""
            SELECT
                COALESCE(NULLIF(video_major_category, ''), '未分类') AS name,
                COUNT(*) AS video_count,
                SUM(play_count) AS total_views,
                AVG(CASE WHEN is_ad = 1 THEN 1.0 ELSE 0.0 END) AS ad_ratio,
                AVG(CASE WHEN is_ai_generated = 1 THEN 1.0 ELSE 0.0 END) AS ai_ratio
            FROM videos
            WHERE (? = '' OR country = ?)
            GROUP BY COALESCE(NULLIF(video_major_category, ''), '未分类')
            ORDER BY total_views DESC
            LIMIT 200
            """,
            (country, country),
        ).fetchall()
    return [
        {
            "id": f"cat-{index + 1}",
            "name": row["name"],
            "level": 1,
            "heatScore": row["total_views"] or 0,
            "growthRate": 0,
            "videoCount": row["video_count"] or 0,
            "totalViews": row["total_views"] or 0,
            "adRatio": row["ad_ratio"] or 0,
            "aiRatio": row["ai_ratio"] or 0,
            "children": [],
        }
        for index, row in enumerate(rows)
    ]


@app.get("/api/dashboard/stats")
def dashboard_stats(dateRange: str = "14", country: str = "") -> Dict[str, Any]:
    days = parse_days(dateRange)
    start_date = (datetime.now().date() - timedelta(days=days - 1)).isoformat()
    today = today_str()
    trend_dates = [(datetime.now().date() - timedelta(days=days - 1 - i)).isoformat() for i in range(days)]
    country = country.upper() if country.upper() in {"US", "MX"} else ""
    country_clause = " AND country = ?" if country else ""
    country_params: List[Any] = [country] if country else []

    with get_connection() as conn:
        trend_rows = conn.execute(
            f"""
            SELECT substr(COALESCE(NULLIF(publish_date, ''), first_seen_at), 1, 10) AS day,
                   SUM(play_count) AS views,
                   SUM(CASE WHEN is_ad = 1 THEN play_count ELSE 0 END) AS ad_views
            FROM videos
            WHERE substr(COALESCE(NULLIF(publish_date, ''), first_seen_at), 1, 10) >= ?{country_clause}
            GROUP BY day
            """,
            (start_date, *country_params),
        ).fetchall()
        trend_map = {row["day"]: row for row in trend_rows}

        content = conn.execute(
            f"""
            SELECT COUNT(*) AS total,
                   SUM(CASE WHEN is_ad = 1 THEN 1 ELSE 0 END) AS ad_total,
                   SUM(CASE WHEN is_ai_generated = 1 THEN 1 ELSE 0 END) AS ai_total,
                   SUM(CASE WHEN is_ad = 1 AND is_ai_generated = 1 THEN 1 ELSE 0 END) AS ai_ad_total
            FROM videos
            WHERE substr(COALESCE(NULLIF(publish_date, ''), first_seen_at), 1, 10) >= ?{country_clause}
            """,
            (start_date, *country_params),
        ).fetchone()

        today_products = conn.execute(
            f"""
            SELECT id, name, category1, category2, category3, video_count
            FROM products
            WHERE substr(first_seen_at, 1, 10) = ?{country_clause}
            ORDER BY video_count DESC
            LIMIT 20
            """,
            (today, *country_params),
        ).fetchall()

        top_products = conn.execute(
            """
            SELECT p.id, p.name, p.growth_rate_3d,
                   COALESCE(SUM(v.play_count), 0) AS views
            FROM products p
            LEFT JOIN video_products vp ON vp.product_id = p.id
            LEFT JOIN videos v ON v.id = vp.video_id
            WHERE (? = '' OR p.country = ?)
            GROUP BY p.id
            ORDER BY views DESC
            LIMIT 20
            """,
            (country, country),
        ).fetchall()

        high_categories = conn.execute(
            f"""
            SELECT COALESCE(NULLIF(video_major_category, ''), '未分类') AS name,
                   COUNT(*) AS video_count,
                   SUM(play_count) AS views
            FROM videos
            WHERE (? = '' OR country = ?)
            GROUP BY COALESCE(NULLIF(video_major_category, ''), '未分类')
            ORDER BY views DESC
            LIMIT 10
            """,
            (country, country),
        ).fetchall()

    total = content["total"] or 0
    ad_total = content["ad_total"] or 0
    ai_total = content["ai_total"] or 0
    ai_ad_total = content["ai_ad_total"] or 0
    real_total = max(total - ai_total, 0)
    real_ad_total = max(ad_total - ai_ad_total, 0)

    total_views_trend = []
    for date_text in trend_dates:
        row = trend_map.get(date_text)
        total_views_trend.append(
            {
                "date": date_text[5:],
                "views": row["views"] if row else 0,
                "adViews": row["ad_views"] if row else 0,
                "categoryData": {},
                "aiData": {},
                "productData": {},
            }
        )

    return {
        "todayNewProducts": {
            "value": len(today_products),
            "trend": 0,
            "history": [],
            "list": [
                {
                    "pid": row["id"],
                    "name": row["name"] or f"PID {row['id']}",
                    "category": row["category1"] or "",
                    "categoryPath": " > ".join(part for part in [row["category1"], row["category2"], row["category3"]] if part),
                    "views": row["video_count"] or 0,
                }
                for row in today_products
            ],
        },
        "viewsGrowthRate": {"value": 0, "trend": 0, "history": [], "countryDetails": []},
        "todayNewHitsRate": {"value": 0, "trend": 0, "history": [], "details": []},
        "highGrowthCategories": {
            "value": len(high_categories),
            "trend": 0,
            "history": [],
            "list": [{"name": row["name"], "growth": 0} for row in high_categories],
        },
        "contentStructure": {
            "total": total,
            "totalAd": ad_total,
            "totalOrganic": max(total - ad_total, 0),
            "aiVideos": {
                "total": ai_total,
                "ad": ai_ad_total,
                "organic": max(ai_total - ai_ad_total, 0),
                "ratio": ai_total / total if total else 0,
            },
            "realVideos": {
                "total": real_total,
                "ad": real_ad_total,
                "organic": max(real_total - real_ad_total, 0),
                "ratio": real_total / total if total else 0,
            },
        },
        "topGrowthPids": [
            {
                "pid": row["id"],
                "productName": row["name"] or f"PID {row['id']}",
                "growthRate": row["growth_rate_3d"] or 0,
                "views": row["views"] or 0,
            }
            for row in top_products
        ],
        "totalViewsTrend": total_views_trend,
    }


@app.post("/api/crawl/accounts")
def crawl_accounts(payload: CrawlAccountsRequest, background_tasks: BackgroundTasks) -> Dict[str, Any]:
    handles = parse_handles(payload.accounts if payload.accounts is not None else payload.handles)
    if not handles:
        raise HTTPException(
            status_code=400,
            detail="请输入至少一个 TikTok 账号，支持 username、@username 或 https://www.tiktok.com/@username",
        )
    product_country = payload.product_country.upper()
    if product_country not in {"AUTO", "US", "MX"}:
        product_country = "AUTO"

    job_id = uuid.uuid4().hex
    print(f"[crawl:{job_id}] queued handles={handles} limit={payload.video_limit} country={product_country}", flush=True)
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO crawl_jobs (
                id, status, handles, video_limit, product_country,
                total_accounts, succeeded, failed, created_at
            )
            VALUES (?, 'queued', ?, ?, ?, ?, 0, 0, ?)
            """,
            (job_id, json_dumps(handles), payload.video_limit, product_country, len(handles), now_iso()),
        )
    background_tasks.add_task(
        run_crawl_job,
        job_id,
        handles,
        payload.video_limit,
        product_country,
        payload.concurrency,
        payload.include_raw,
    )
    return {"jobId": job_id, "status": "queued", "handles": handles, "videoLimit": payload.video_limit}


@app.get("/api/crawl/jobs")
def crawl_jobs(limit: int = Query(20, ge=1, le=200)) -> List[Dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM crawl_jobs ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [
        {
            "id": row["id"],
            "status": row["status"],
            "handles": json_loads(row["handles"], []),
            "videoLimit": row["video_limit"],
            "productCountry": row["product_country"],
            "totalAccounts": row["total_accounts"],
            "succeeded": row["succeeded"],
            "failed": row["failed"],
            "error": row["error"],
            "createdAt": row["created_at"],
            "startedAt": row["started_at"],
            "finishedAt": row["finished_at"],
        }
        for row in rows
    ]


@app.get("/api/crawl/jobs/{job_id}")
def crawl_job(job_id: str) -> Dict[str, Any]:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM crawl_jobs WHERE id = ?", (job_id,)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Crawl job not found")
    return {
        "id": row["id"],
        "status": row["status"],
        "handles": json_loads(row["handles"], []),
        "videoLimit": row["video_limit"],
        "productCountry": row["product_country"],
        "totalAccounts": row["total_accounts"],
        "succeeded": row["succeeded"],
        "failed": row["failed"],
        "error": row["error"],
        "createdAt": row["created_at"],
        "startedAt": row["started_at"],
        "finishedAt": row["finished_at"],
    }


if __name__ == "__main__":
    import uvicorn

    init_db()
    uvicorn.run("main:app", host="0.0.0.0", port=18650, reload=False)
