from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

try:
    from curl_cffi import requests  # type: ignore
except Exception:
    import requests as _stdlib_requests

    class _RequestsCompat:
        @staticmethod
        def Session(*args: Any, **kwargs: Any) -> Any:
            proxies = kwargs.pop("proxies", None)
            verify = kwargs.pop("verify", None)
            kwargs.pop("impersonate", None)
            session = _stdlib_requests.Session()
            if proxies:
                session.proxies.update(proxies)
            if verify is not None:
                session.verify = verify
            return session

    requests = _RequestsCompat()  # type: ignore


TARGET_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36 Edg/146.0.0.0"
)
BASE_DIR = Path(__file__).resolve().parent

# This file is self-contained. Do not share it because it embeds TikTok cookies and API keys.
EMBEDDED_ENV = {
    "TIKTOK_COOKIE": "\"",
    "tiktok_webapp_theme_source": "auto; delay_guest_mode_vid=5; ttwid=1%7C6OEN_lQLX1ncq6-YfpGOiUJ5kxRhBacsWIh4NJMKEFc%7C1769591357%7C6eed73b1e2a66528b468bea7d5691608dd29399d657ecd96b729324f8eb2eaa0; tt_chain_token=UYIaOtHfEp6Fod7Q8TsPCQ==; d_ticket=a475002bcb1b37570b7f77fdf8b5ac3685a33; sid_guard=7f62e6a44ee57f3e59990d2e9bfeee92%7C1769603593%7C15552000%7CMon%2C+27-Jul-2026+12%3A33%3A13+GMT; uid_tt=4b45e33a084ff3f3cef98b7ec251499881084c7c337fb341bf992addce7860e9; uid_tt_ss=4b45e33a084ff3f3cef98b7ec251499881084c7c337fb341bf992addce7860e9; sid_tt=7f62e6a44ee57f3e59990d2e9bfeee92; sessionid=7f62e6a44ee57f3e59990d2e9bfeee92; sessionid_ss=7f62e6a44ee57f3e59990d2e9bfeee92; tt_session_tlb_tag=sttt%7C2%7Cf2LmpE7lfz5ZmQ0um_7ukv________-35C9GN7WpdnDWDK-f4pcCEL9apiLBpuFj4Sryl4TBwT4%3D; sid_ucp_v1=1.0.1-KDQ0N2JhZmE3Mjk5ZTQ1ZWRkM2RiMjRlYzc0Y2FmODYxNDU1ZDIxZDYKIgiriMKE_LD592YQiYToywYYswsgDDDvy7-3BjgEQOoHSAQQBBoHdXNlYXN0OCIgN2Y2MmU2YTQ0ZWU1N2YzZTU5OTkwZDJlOWJmZWVlOTIyTgoghchoGnTMigbVJAgVI9Uslk5mO63USoj79zndEkd6YOgSICdqtmKbaxUhaVg27Qf9I-YTh8upp3mDMJWG0ZIDOpNwGAEiBnRpa3Rvaw; ssid_ucp_v1=1.0.1-KDQ0N2JhZmE3Mjk5ZTQ1ZWRkM2RiMjRlYzc0Y2FmODYxNDU1ZDIxZDYKIgiriMKE_LD592YQiYToywYYswsgDDDvy7-3BjgEQOoHSAQQBBoHdXNlYXN0OCIgN2Y2MmU2YTQ0ZWU1N2YzZTU5OTkwZDJlOWJmZWVlOTIyTgoghchoGnTMigbVJAgVI9Uslk5mO63USoj79zndEkd6YOgSICdqtmKbaxUhaVg27Qf9I-YTh8upp3mDMJWG0ZIDOpNwGAEiBnRpa3Rvaw; store-idc=useast5; store-country-code=us; store-country-code-src=uid; tt-target-idc=useast5; tt-target-idc-sign=EzeifyR2Vx4KmQ3qFfZw4XV7MuGEqLeRXsa8TdDuduL_QRVlGJiLirNW2xvXXursKoST56mnEtwXEQqLOr_fTEs08zqkirXLXWqr2k9zhvgCZF_13vwlzWAJ3kopobXdJfiMteSGcZZ676REa0BStltTMg1LyhyhkOTDC0S_A3S-aI4gA-BRej7Q5VzIVsGpITtLYNA7BZe2ooT9F6Ni8GLeg3dcQNWgDY3eNIJ7XWaw3v5-yFmUdXB_9A323QNrsAGhp4MbLp7TXCIaQfC66k1tlvji3Gl-Qn1bWYHmvAB4RR_yphA8mJBVyqeQD3jeS4pNcdXfzm8HJ2GncYWHK5VTZvTOZnc3-llJLqaIIaJb5uXjtxEn3wHHl67eECfw4Mo14JPeO1QDGM-9XSQflsl8dcvnw9Wm2vTpptSzzuspiqbS4qIcGbdccDVwemInqZtcJGmKdmkHBi3MqcZzAPBqhXfVM_3wJPRLW6-k3QwXjARqdvim9lC0VWgz3ObQ; last_login_method=handle; tt_ticket_guard_client_web_domain=2; _tt_enable_cookie=1; _ga=GA1.1.357427991.1770275302; _fbp=fb.1.1770275302868.1859299899; _gtmeec=e30%3D; _fbp=fb.1.1770275302868.1859299899; sid_guard_tiktokseller=e10863fedbfc1de211bc9d677f1f1c79%7C1770275393%7C259196%7CSun%2C+08-Feb-2026+07%3A09%3A49+GMT; tt_ticket_guard_client_data=eyJ0dC10aWNrZXQtZ3VhcmQtdmVyc2lvbiI6MiwidHQtdGlja2V0LWd1YXJkLWl0ZXJhdGlvbi12ZXJzaW9uIjoxLCJ0dC10aWNrZXQtZ3VhcmQtc2NlbmUiOiJ0dF9zZWxsZXIiLCJ0dC10aWNrZXQtZ3VhcmQtb3JpZ2luLWNyeXB0Ijoie1wiZWNfcHJpdmF0ZUtleVwiOlwiLS0tLS1CRUdJTiBQUklWQVRFIEtFWS0tLS0tXFxyXFxuTUlHSEFnRUFNQk1HQnlxR1NNNDlBZ0VHQ0NxR1NNNDlBd0VIQkcwd2F3SUJBUVFnN21FaUg0bzk5Z0IzZVZUNVxcclxcbjRJM3QyRUNkdG5wSzdabTFZdGhrZndUVDIxdWhSQU5DQUFRaTBscGV5VG1WY1dZeWhRYjlNOC9yS2JxK0c5aFdcXHJcXG53Rm1HZmttRGlBMS8zR2hRZldWbW05TGlpbFp0TEl6N0h4Y0liRE1FajE2ZHNzN0pkaEl2UzFXb1xcclxcbi0tLS0tRU5EIFBSSVZBVEUgS0VZLS0tLS1cXHJcXG5cIixcImVjX3B1YmxpY0tleVwiOlwiLS0tLS1CRUdJTiBQVUJMSUMgS0VZLS0tLS1cXHJcXG5NRmt3RXdZSEtvWkl6ajBDQVFZSUtvWkl6ajBEQVFjRFFnQUVJdEphWHNrNWxYRm1Nb1VHL1RQUDZ5bTZ2aHZZXFxyXFxuVnNCWmhuNUpnNGdOZjl4b1VIMWxacHZTNG9wV2JTeU0reDhYQ0d3ekJJOWVuYkxPeVhZU0wwdFZxQT09XFxyXFxuLS0tLS1FTkQgUFVCTElDIEtFWS0tLS0tXFxyXFxuXCIsXCJlY19jc3JcIjpcIlwifSIsInR0LXRpY2tldC1ndWFyZC1wdWJsaWMta2V5IjoiQkNMU1dsN0pPWlZ4WmpLRkJ2MHp6K3NwdXI0YjJGYkFXWVorU1lPSURYL2NhRkI5WldhYjB1S0tWbTBzalBzZkZ3aHNNd1NQWHAyeXpzbDJFaTlMVmFnPSIsInR0LXRpY2tldC1ndWFyZC13ZWItdmVyc2lvbiI6MX0%3D; _ga_BZBQ2QHQSP=GS2.1.s1770275302$o1$g1$t1770275635$j56$l0$h2052795537; ttcsid_CMSS13RC77U1PJEFQUB0=1770275302406::hlMzyc5RFKWIHU8rPOkb.1.1770275654386.1; ttcsid=1770275302407::hJmHAIlToZMdGD1NgrGX.1.1770275654386.0::1.332020.161594::355112.35.1626.394::352714.8.0; _ttp=39F1h0jHYAsnPTzJyMt0qLFDK6H; living_user_id=955651339391; d_ticket_ads=9c001f10f55465d79f0755436093c39f85a33; sid_guard_ads=7a83f669bf3af2a97e90d2b1dbd716e7%7C1773031196%7C259199%7CThu%2C+12-Mar-2026+04%3A39%3A55+GMT; cookie-consent={%22optional%22:true%2C%22ga%22:true%2C%22af%22:true%2C%22fbp%22:true%2C%22lip%22:true%2C%22bing%22:true%2C%22ttads%22:true%2C%22reddit%22:true%2C%22hubspot%22:true%2C%22version%22:%22v10%22}; tt_csrf_token=RQgahhOL-Ys-DhLl6N3tF_0D_E1VCTXI_Q9Y; passport_fe_beating_status=true; s_v_web_id=verify_mnjx3wgg_0h32AG8v_Mvws_4t68_B1Cv_9OinnV7F6FuY; perf_feed_cache={%22expireTimestamp%22:1775462400000%2C%22itemIds%22:[%227616959884885560590%22]}; passport_csrf_token=88977f6871f18618972aa5d88ccc63d5; passport_csrf_token_default=88977f6871f18618972aa5d88ccc63d5; odin_tt=33fde70ea3d9cc4a1d58a605d3454b74c2a59478ac7b36e4af19178d5248d7afda7484912c7e36e78cf884cf4a9185e8bd03238c69eca8759ab40f69006367c37ff6c7effda40990b2d26cf1730eb99e; tiktok_webapp_theme=light; ttwid=1%7C6OEN_lQLX1ncq6-YfpGOiUJ5kxRhBacsWIh4NJMKEFc%7C1775364774%7C9e6c7e4b2e98a9ee5aeaad555a5e06c7a4bfbc503b6127fadada5a8ed04cd39d; store-country-sign=MEIEDIHuHqt0sKMHaVyLhAQgJBGIqbYhsC6cC_owmbhasPUXMtYi1vzAXKWBDIGY0ukEECdCXWCWkRTjoZM7DkXPgMQ; msToken=r9VmPxDh1h-ZPvT4MsN3VhFutx5WK4s93hzIl4ki5G_jRqiStvW1TVGny94aOGtFj8nEfkMwWF1c5Xf8FZgQ8XqP78kMsN7HWbJ8ZN9RKGUWzCEQl7ZXc0PkIaDmZ8ALbkjwT_03fqgYQOLgTtHKDClbGsA=; msToken=hebAIzW_DCw5dLJNYbaSiaZty_AFyuQDXy5eyMxRrWIyvlPbw5VyJGmc6XrCa4LGQR_NCpAlU_ZEzP4RjAt9DIUMp0qn1JWtsdtGdP2N2-l9Prptbql1QyCS1APgivXKmwdaVrtXpIEu39sxEc_DtLJbMw==",
    "TIKTOK_PROXY": "http://127.0.0.1:10808",
    "TIKTOK_ACCEPT_LANGUAGE": "zh-CN,zh;q=0.9,en-US;q=0.8,en;q=0.7,es-MX;q=0.6,es;q=0.5",
    "TIKTOK_WEB_LANGUAGE": "en",
    "TIKTOK_BROWSER_LANGUAGE": "en-US",
    "TIKTOK_LANGUAGE": "zh-Hans",
    "TIKTOK_TZ_NAME": "America/Mexico_City",
    "TIKTOK_DEVICE_ID": "7600336971252516382"
}
EMBEDDED_TRANSLATION_CACHE = {
    "Office Stationery & Supplies": "办公文具及用品"
}
_TRANSLATION_CACHE = dict(EMBEDDED_TRANSLATION_CACHE)

TRANSLATION_DICT_FILE = BASE_DIR / "translation_dict.json"


def _load_file_dict() -> Dict[str, str]:
    if TRANSLATION_DICT_FILE.exists():
        try:
            data = json.loads(TRANSLATION_DICT_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def _save_file_dict(d: Dict[str, str]) -> None:
    try:
        TRANSLATION_DICT_FILE.write_text(
            json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except Exception:
        pass


_file_dict = _load_file_dict()
if _file_dict:
    _TRANSLATION_CACHE.update(_file_dict)


def _load_local_env_files() -> None:
    for key, value in EMBEDDED_ENV.items():
        if value and key not in os.environ:
            os.environ[key] = str(value)


_load_local_env_files()

DEFAULT_ACCEPT_LANGUAGE = os.getenv(
    "TIKTOK_ACCEPT_LANGUAGE",
    "zh-CN,zh;q=0.9,en-US;q=0.8,en;q=0.7,es-MX;q=0.6,es;q=0.5",
)
DEFAULT_WEB_LANGUAGE = os.getenv("TIKTOK_WEB_LANGUAGE", "en")
DEFAULT_BROWSER_LANGUAGE = os.getenv("TIKTOK_BROWSER_LANGUAGE", "en-US")
DEFAULT_LANGUAGE = os.getenv("TIKTOK_LANGUAGE", "zh-Hans")
DEFAULT_REGION = os.getenv("TIKTOK_REGION", "").strip().upper()
DEFAULT_PRIORITY_REGION = os.getenv("TIKTOK_PRIORITY_REGION", "").strip().upper()
DEFAULT_TZ_NAME = os.getenv("TIKTOK_TZ_NAME", "America/Mexico_City")
DEFAULT_PROXY = os.getenv("TIKTOK_DEFAULT_PROXY", "http://127.0.0.1:10808")
DEFAULT_DEVICE_ID = os.getenv("TIKTOK_DEVICE_ID", "7600336971252516382")
BAIDU_TRANSLATE_API_URL = "https://fanyi-api.baidu.com/api/trans/vip/translate"
BAIDU_TRANSLATE_LAST_TS = 0.0
TRANSLATION_CACHE_LOCK = threading.Lock()
BAIDU_TRANSLATE_LOCK = threading.Lock()


CATEGORY_MAP = {
    120: "全部 / 聚合入口（非内容类目）",
    119: "唱歌 / 跳舞",
    118: "科技 / 数码",
    117: "健身 / 健康",
    116: "知识 / 教育",
    115: "汽车",
    114: "社会 / 观点 / 纪实",
    113: "宠物 / 动物",
    112: "体育 / 运动",
    111: "美食",
    110: "对口型 / 模仿表演",
    109: "穿搭 / 服饰",
    108: "剧情 / 短剧 / 演绎",
    107: "情感 / 恋爱 / 两性关系",
    106: "家庭 / 亲子",
    105: "日常 / 生活记录",
    104: "搞笑 / 幽默",
    103: "游戏",
    102: "美妆 / 护肤",
    101: "综艺 / 剧集 / 节目剪辑",
    100: "动漫 / 二次元",
}

DIVERSIFICATION_MAP = {
    **CATEGORY_MAP,
    10000: "剧情搞笑（剧本式喜剧表演）",
    10001: "路人整蛊 / 恶作剧",
    10002: "搞笑翻车 / 失败瞬间",
    10003: "搞笑内容（泛搞笑）",
    10004: "剧情短剧 / 情景剧",
    10005: "跳舞",
    10006: "魔术",
    10008: "专业特效 / 高级视觉效果",
    10009: "唱歌 / 乐器演奏",
    10011: "才艺（未细分）",
    10012: "恋爱 / 情感",
    10013: "励志 / 激励",
    10014: "日记 / Vlog",
    10015: "校园生活",
    10017: "婴儿 / 宝宝",
    10018: "家庭",
    10019: "宠物",
    10020: "农场动物",
    10021: "动物（泛）",
    10022: "环保",
    10024: "社会新闻",
    10025: "美发",
    10026: "美妆",
    10027: "美容护理（泛）",
    10028: "美甲",
    10029: "穿搭",
    10032: "美妆穿搭（泛）",
    10033: "DIY / 手工",
    10034: "生活技巧",
    10035: "平面设计 / 视觉艺术",
    10036: "艺术创作",
    10037: "解压 / 舒适视频",
    10039: "食物展示",
    10040: "烹饪 / 做饭",
    10041: "吃播 / 试吃",
    10042: "饮品",
    10043: "旅行",
    10044: "家居 / 园艺",
    10045: "影视作品",
    10046: "音乐",
    10047: "戏剧 / 舞台",
    10049: "娱乐新闻",
    10050: "玩具 / 收藏",
    10051: "角色扮演",
    10052: "漫画 / 动画 / 二次元",
    10056: "电子游戏",
    10057: "非电子游戏",
    10058: "极限运动",
    10059: "传统体育",
    10060: "体育新闻",
    10061: "健身",
    10062: "汽车 / 卡车 / 摩托",
    10063: "汽车（泛）",
    10064: "钓鱼 / 狩猎 / 露营 / 风景 / 植物",
    10067: "科技产品 / 资讯",
    10068: "学校教育",
    10070: "工作 / 职业",
    10071: "对口型",
    10073: "自拍",
    10080: "手指舞 / 基础舞蹈",
    10081: "街头采访 / 社会实验",
    10082: "摄影",
    10085: "美食探店 / 推荐",
    10086: "娱乐 / 休闲设施",
    10087: "社会议题",
    10088: "明星剪辑 / 综艺",
    10089: "灵异 / 恐怖",
    10091: "职业 / 个人成长",
    10092: "人文",
    10093: "商业 / 金融",
    10094: "科学",
    10095: "软件 / 应用",
    10096: "健康 / 养生",
}

def clean_input(value: Any) -> str:
    text = "" if value is None else str(value).strip()
    if len(text) >= 2 and ((text[0] == text[-1] == '"') or (text[0] == text[-1] == "'")):
        text = text[1:-1].strip()
    return text


def normalize_handle(value: str) -> str:
    text = clean_input(value).rstrip("/")
    if not text:
        return ""

    match = re.search(r"tiktok\.com/@([^/?#]+)", text, flags=re.IGNORECASE)
    if match:
        text = match.group(1)
    elif text.startswith("@"):
        text = text[1:]

    text = text.strip()
    if not re.fullmatch(r"[A-Za-z0-9._-]+", text):
        return ""
    return text


def parse_handles_text(text: str) -> List[str]:
    handles: List[str] = []
    seen: set[str] = set()
    for part in re.split(r"[\n\r,;\t ]+", text or ""):
        handle = normalize_handle(part)
        if handle and handle not in seen:
            seen.add(handle)
            handles.append(handle)
    return handles


def try_json_load(value: Any) -> Optional[Any]:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    if not ((text.startswith("{") and text.endswith("}")) or (text.startswith("[") and text.endswith("]"))):
        return None
    try:
        return json.loads(text)
    except Exception:
        return None


def ts_to_str(value: Any) -> str:
    try:
        if value in (None, ""):
            return "未知时间"
        return datetime.fromtimestamp(int(value)).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return str(value)


def safe_int(value: Any) -> Any:
    try:
        if value in (None, ""):
            return ""
        return int(value)
    except Exception:
        return value


def safe_metric_int(value: Any) -> int:
    try:
        if value in (None, ""):
            return 0
        return int(value)
    except Exception:
        try:
            return int(float(value))
        except Exception:
            return 0


def safe_metric_float(value: Any, digits: int = 2) -> float:
    try:
        if value in (None, ""):
            return 0.0
        return round(float(value), digits)
    except Exception:
        return 0.0


def get_first_existing(data: Any, *keys: str) -> Any:
    if not isinstance(data, dict):
        return None
    for key in keys:
        if key in data and data.get(key) is not None:
            return data.get(key)
    return None


def bool_to_zh_yes_no(value: Any) -> str:
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, (int, float)):
        return "是" if int(value) != 0 else "否"
    text = str(value).strip().lower()
    if text in {"true", "1", "yes", "y", "on"}:
        return "是"
    if text in {"false", "0", "no", "n", "off", "", "none", "null"}:
        return "否"
    return "是" if text else "否"


def map_category_name(value: Any, mapping: Dict[int, str]) -> str:
    try:
        key = int(str(value).strip())
    except Exception:
        return ""
    return mapping.get(key, str(key))


def estimate_register_time_from_uid(uid: Any) -> str:
    try:
        uid_int = int(str(uid).strip())
    except Exception:
        return ""

    now_ts = datetime.now(timezone.utc).timestamp()
    min_ts = datetime(2016, 1, 1, tzinfo=timezone.utc).timestamp()
    max_ts = now_ts + 86400
    for shift, divisor in ((22, 1000), (32, 1)):
        try:
            ts = (uid_int >> shift) / divisor
            if min_ts <= ts <= max_ts:
                return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            pass
    return ""


def make_safe_filename(stem: Any, fallback: str = "output") -> str:
    text = "" if stem is None else str(stem).strip()
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", text)
    return text.strip(". ") or fallback


def save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def extract_embedded_json_candidates(html: str) -> Iterable[str]:
    pattern = r'<script[^>]*\bid=["\'](SIGI_STATE|__UNIVERSAL_DATA_FOR_REHYDRATION__)["\'][^>]*>(.*?)</script>'
    for match in re.finditer(pattern, html, flags=re.DOTALL | re.IGNORECASE):
        content = (match.group(2) or "").strip()
        if content:
            yield content


def find_author_info_in_page(parsed: Any) -> Optional[Dict[str, Any]]:
    if isinstance(parsed, dict):
        scope = parsed.get("__DEFAULT_SCOPE__")
        if isinstance(scope, dict):
            candidate = scope.get("webapp.user-detail")
            if isinstance(candidate, dict):
                user_info = candidate.get("userInfo")
                if isinstance(user_info, dict):
                    user = user_info.get("user") or {}
                    stats = user_info.get("stats") or user_info.get("statsV2") or {}
                    if isinstance(user, dict):
                        return {"user": user, "stats": stats}
        for item in parsed.values():
            found = find_author_info_in_page(item)
            if found:
                return found
    elif isinstance(parsed, list):
        for item in parsed:
            found = find_author_info_in_page(item)
            if found:
                return found
    return None


def parse_author_info_from_html(html: str) -> Dict[str, Any]:
    for candidate in extract_embedded_json_candidates(html):
        parsed = try_json_load(candidate)
        if parsed is None:
            continue
        found = find_author_info_in_page(parsed)
        if found:
            return found

    match_sec = re.search(r'"secUid"\s*:\s*"([^"]+)"', html)
    if match_sec:
        user: Dict[str, Any] = {"secUid": match_sec.group(1)}
        match_unique = re.search(r'"uniqueId"\s*:\s*"([^"]+)"', html)
        if match_unique:
            user["uniqueId"] = match_unique.group(1)
        match_uid = re.search(r'"id"\s*:\s*"([0-9]{5,})"', html)
        if match_uid:
            user["id"] = match_uid.group(1)

        stats: Dict[str, Any] = {}
        for key in ("followerCount", "followingCount", "heartCount", "videoCount"):
            match_num = re.search(rf'"{key}"\s*:\s*(\d+)', html)
            if match_num:
                stats[key] = int(match_num.group(1))
        return {"user": user, "stats": stats}

    return {"user": {}, "stats": {}}


def extract_cookie_value(cookie: str, key: str) -> str:
    if not cookie or not key:
        return ""
    match = re.search(rf"(?:^|;\s*){re.escape(key)}=([^;]+)", cookie)
    return urllib.parse.unquote(match.group(1)) if match else ""


def _normalize_region(region: str) -> str:
    return clean_input(region).upper()


def _cookie_region(cookie: str) -> str:
    return _normalize_region(extract_cookie_value(cookie, "store-country-code"))


def _load_cookie_values_from_file(path: Path) -> Dict[str, str]:
    if not path.exists() or not path.is_file():
        return {}
    try:
        content = path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return {}

    if path.name.lower() == ".env":
        values: Dict[str, str] = {}
        for line in content.splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            if key in {"TIKTOK_COOKIE", "TIKTOK_COOKIE_MX", "TIKTOK_COOKIE_US", "TIKTOK_PROXY"}:
                cleaned = clean_input(value)
                if cleaned:
                    values[key] = cleaned
        return values

    raw_cookie = clean_input(content)
    return {"TIKTOK_COOKIE": raw_cookie} if raw_cookie else {}


def _resolve_cookie_sources() -> Dict[str, str]:
    values: Dict[str, str] = {}
    for key in ("TIKTOK_COOKIE", "TIKTOK_COOKIE_MX", "TIKTOK_COOKIE_US"):
        value = clean_input(os.getenv(key, ""))
        if value:
            values[key] = value
    return values


def resolve_cookie(region: Optional[str] = None) -> str:
    values = _resolve_cookie_sources()
    if region is None:
        return values.get("TIKTOK_COOKIE") or values.get("TIKTOK_COOKIE_MX") or values.get("TIKTOK_COOKIE_US") or ""

    target_region = _normalize_region(region)
    if target_region in {"MX", "US"}:
        exact_cookie = values.get(f"TIKTOK_COOKIE_{target_region}", "")
        if exact_cookie:
            return exact_cookie

    generic_cookie = values.get("TIKTOK_COOKIE", "")
    if not generic_cookie:
        return ""

    cookie_region = _cookie_region(generic_cookie)
    if not target_region:
        return "" if cookie_region else generic_cookie
    if cookie_region and cookie_region != target_region:
        return ""
    return generic_cookie


def get_session_cookie_value(session: Any, key: str) -> str:
    cookie_jar = getattr(session, "cookies", None)
    if not cookie_jar:
        return ""
    try:
        value = cookie_jar.get(key)
        if value:
            return urllib.parse.unquote(str(value))
    except Exception:
        pass
    try:
        for cookie in cookie_jar:
            if getattr(cookie, "name", "") == key:
                return urllib.parse.unquote(str(getattr(cookie, "value", "")))
    except Exception:
        pass
    return ""


def _normalize_proxy_value(proxy: str) -> str:
    proxy = clean_input(proxy)
    if not proxy:
        return ""
    if proxy.lower() in {"direct", "none", "off", "0", "false", "no"}:
        return ""
    if "://" not in proxy:
        proxy = f"http://{proxy}"
    return proxy


def resolve_proxies() -> Optional[Dict[str, str]]:
    candidates = [
        os.getenv("TIKTOK_PROXY", ""),
        os.getenv("https_proxy", ""),
        os.getenv("HTTPS_PROXY", ""),
        os.getenv("http_proxy", ""),
        os.getenv("HTTP_PROXY", ""),
        DEFAULT_PROXY,
    ]
    for raw in candidates:
        proxy = _normalize_proxy_value(raw)
        if proxy:
            return {"http": proxy, "https": proxy}
    return None


def create_tiktok_session(proxies: Optional[Dict[str, str]]) -> Any:
    return requests.Session(impersonate="chrome120", proxies=proxies, verify=False)


def build_profile_headers(cookie: str, accept_language: str = DEFAULT_ACCEPT_LANGUAGE) -> Dict[str, str]:
    headers = {
        "User-Agent": TARGET_UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
        "Accept-Language": accept_language,
        "sec-ch-ua": '"Not(A:Brand";v="99", "Microsoft Edge";v="146", "Chromium";v="146"',
        "sec-ch-ua-mobile": "?0",
        "sec-ch-ua-platform": '"Windows"',
    }
    if cookie:
        headers["Cookie"] = cookie
    return headers


def build_creator_item_list_params(
    sec_uid: str,
    count: int = 15,
    cursor: Optional[int] = None,
    verify_fp: str = "",
    *,
    app_language: str = DEFAULT_WEB_LANGUAGE,
    browser_language: str = DEFAULT_BROWSER_LANGUAGE,
    language: str = DEFAULT_LANGUAGE,
    priority_region: str = DEFAULT_PRIORITY_REGION,
    region: str = DEFAULT_REGION,
    tz_name: str = DEFAULT_TZ_NAME,
    webcast_language: str = DEFAULT_LANGUAGE,
) -> Dict[str, str]:
    return {
        "aid": "1988",
        "app_language": app_language,
        "app_name": "tiktok_web",
        "browser_language": browser_language,
        "browser_name": "Mozilla",
        "browser_online": "true",
        "browser_platform": "Win32",
        "browser_version": "5.0 (Windows)",
        "channel": "tiktok_web",
        "cookie_enabled": "true",
        "count": str(max(1, min(15, count))),
        "cursor": str(cursor if cursor is not None else int(time.time() * 1000)),
        "device_id": DEFAULT_DEVICE_ID,
        "device_platform": "web_pc",
        "focus_state": "true",
        "from_page": "user",
        "history_len": "2",
        "is_fullscreen": "false",
        "is_page_visible": "true",
        "language": language,
        "os": "windows",
        "priority_region": priority_region,
        "referer": "",
        "region": region,
        "screen_height": "1080",
        "screen_width": "1920",
        "secUid": sec_uid,
        "type": "1",
        "tz_name": tz_name,
        "verifyFp": verify_fp,
        "webcast_language": webcast_language,
    }


def build_request_profiles() -> List[Dict[str, str]]:
    profiles: List[Dict[str, str]] = []

    def add_profile(
        name: str,
        *,
        app_language: str,
        browser_language: str,
        language: str,
        region: str,
        priority_region: str,
        tz_name: str,
        webcast_language: str,
        accept_language: str,
    ) -> None:
        profile = {
            "profile_name": name,
            "app_language": app_language,
            "browser_language": browser_language,
            "language": language,
            "region": region,
            "priority_region": priority_region,
            "tz_name": tz_name,
            "webcast_language": webcast_language,
            "accept_language": accept_language,
        }
        if all(existing != profile for existing in profiles):
            profiles.append(profile)

    add_profile(
        "neutral",
        app_language=DEFAULT_WEB_LANGUAGE or "en",
        browser_language=DEFAULT_BROWSER_LANGUAGE or "en-US",
        language=DEFAULT_LANGUAGE or "en",
        region=DEFAULT_REGION,
        priority_region=DEFAULT_PRIORITY_REGION,
        tz_name=DEFAULT_TZ_NAME or "America/Mexico_City",
        webcast_language=DEFAULT_LANGUAGE or "en",
        accept_language=DEFAULT_ACCEPT_LANGUAGE,
    )
    add_profile(
        "mx_es",
        app_language="es",
        browser_language="es-MX",
        language="es",
        region="MX",
        priority_region="MX",
        tz_name="America/Mexico_City",
        webcast_language="es",
        accept_language="es-MX,es;q=0.9,en-US;q=0.8,en;q=0.7",
    )
    add_profile(
        "us_en",
        app_language="en",
        browser_language="en-US",
        language="en",
        region="US",
        priority_region="US",
        tz_name="America/Los_Angeles",
        webcast_language="en",
        accept_language="en-US,en;q=0.9,es-MX;q=0.8,es;q=0.7",
    )
    add_profile(
        "legacy_zh",
        app_language="en",
        browser_language="en-US",
        language="zh-Hans",
        region="US",
        priority_region="",
        tz_name="Asia/Shanghai",
        webcast_language="zh-Hans",
        accept_language="zh-CN,zh;q=0.9,en-US;q=0.8",
    )
    return profiles


def request_profile_region(request_profile: Dict[str, str]) -> str:
    return _normalize_region(request_profile.get("priority_region") or request_profile.get("region") or "")


def _cleanup_category_text(value: Any) -> str:
    text = str(value or "").replace("\\", "/")
    text = re.sub(r"\s*/\s*", "/", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip(" /")


def _load_translation_cache() -> Dict[str, str]:
    return {
        _cleanup_category_text(key): _cleanup_category_text(value)
        for key, value in _TRANSLATION_CACHE.items()
        if _cleanup_category_text(key) and _cleanup_category_text(value)
    }


def _save_translation_cache(cache: Dict[str, str]) -> None:
    _TRANSLATION_CACHE.clear()
    _TRANSLATION_CACHE.update(
        {
            _cleanup_category_text(key): _cleanup_category_text(value)
            for key, value in cache.items()
            if _cleanup_category_text(key) and _cleanup_category_text(value)
        }
    )


def _write_translation_cache_pair(source: str, target: str) -> None:
    source = _cleanup_category_text(source)
    target = _cleanup_category_text(target)
    if not source or not target or source == target:
        return

    with TRANSLATION_CACHE_LOCK:
        cache = _load_translation_cache()
        if cache.get(source) != target:
            cache[source] = target
            _save_translation_cache(cache)

        file_dict = _load_file_dict()
        if file_dict.get(source) != target:
            file_dict[source] = target
            _save_file_dict(file_dict)


def _read_env_value(name: str) -> str:
    value = os.getenv(name, "").strip()
    if value:
        return value.strip('"').strip("'")
    return ""


def _get_baidu_translate_credentials() -> tuple[str, str]:
    appid = (
        _read_env_value("BAIDU_TRANSLATE_APPID")
        or _read_env_value("BAIDU_FANYI_APPID")
        or _read_env_value("BAIDU_APPID")
        or "20260521002617158"
    )
    secret = (
        _read_env_value("BAIDU_TRANSLATE_KEY")
        or _read_env_value("BAIDU_TRANSLATE_SECRET")
        or _read_env_value("BAIDU_FANYI_KEY")
        or _read_env_value("BAIDU_SECRET_KEY")
        or "0J0lQ9ukGS4NTqrPSNoC"
    )
    return appid, secret


def _baidu_translate_text(text: str, *, source_lang: str = "auto", target_lang: str = "zh") -> str:
    global BAIDU_TRANSLATE_LAST_TS

    text = _cleanup_category_text(text)
    if not text:
        return ""

    appid, secret = _get_baidu_translate_credentials()
    if not appid or not secret:
        return ""

    with BAIDU_TRANSLATE_LOCK:
        elapsed = time.monotonic() - BAIDU_TRANSLATE_LAST_TS
        if elapsed < 1.0:
            time.sleep(1.0 - elapsed)
        BAIDU_TRANSLATE_LAST_TS = time.monotonic()

    salt = str(int(time.time() * 1000))
    sign_raw = f"{appid}{text}{salt}{secret}"
    sign = hashlib.md5(sign_raw.encode("utf-8")).hexdigest()
    data = urllib.parse.urlencode({
        "q": text,
        "from": source_lang,
        "to": target_lang,
        "appid": appid,
        "salt": salt,
        "sign": sign,
    }).encode("utf-8")
    request = urllib.request.Request(
        BAIDU_TRANSLATE_API_URL,
        data=data,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            payload = json.loads(response.read().decode("utf-8", errors="replace"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError):
        return ""

    if payload.get("error_code"):
        return ""

    items = payload.get("trans_result") or []
    translated_parts = [
        _cleanup_category_text(item.get("dst"))
        for item in items
        if isinstance(item, dict) and _cleanup_category_text(item.get("dst"))
    ]
    return " / ".join(translated_parts) if translated_parts else ""


def _translate_with_baidu_and_cache(text: str) -> str:
    text = _cleanup_category_text(text)
    if not text:
        return ""

    translated = _baidu_translate_text(text)
    translated = _cleanup_category_text(translated)
    if translated and translated != text:
        _write_translation_cache_pair(text, translated)
        return translated
    return ""


def _contains_chinese(text: str) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff]", text or ""))


def _contains_latin(text: str) -> bool:
    return bool(re.search(r"[A-Za-zÀ-ÿ]", text or ""))


def _localize_category_segment(segment: Any) -> str:
    text = _cleanup_category_text(segment)
    if not text:
        return ""
    if _contains_chinese(text) and not _contains_latin(text):
        return text

    cache = _load_translation_cache()
    cached = cache.get(text)
    if cached:
        return cached

    file_dict = _load_file_dict()
    file_cached = file_dict.get(text)
    if file_cached:
        _write_translation_cache_pair(text, file_cached)
        return file_cached

    translated = _translate_with_baidu_and_cache(text)
    if translated:
        return translated
    return text


def localize_category_path(value: Any) -> str:
    text = _cleanup_category_text(value)
    if not text:
        return ""

    cache = _load_translation_cache()
    cached = cache.get(text)
    if cached:
        return cached

    file_dict = _load_file_dict()
    file_cached = file_dict.get(text)
    if file_cached:
        _write_translation_cache_pair(text, file_cached)
        return file_cached

    parts = [part.strip() for part in text.split("/") if part.strip()]
    if len(parts) <= 1:
        return _localize_category_segment(text)

    baidu_translated = _translate_with_baidu_and_cache(text)
    if baidu_translated:
        return baidu_translated

    return "/".join(_localize_category_segment(part) for part in parts)


def localize_category_summary(value: Any) -> str:
    items: List[str] = []
    seen: set[str] = set()
    for part in str(value or "").split("|"):
        localized = localize_category_path(part)
        if localized and localized not in seen:
            seen.add(localized)
            items.append(localized)
    return " | ".join(items)


def localize_product_name(value: Any) -> str:
    text = _cleanup_category_text(value)
    if not text:
        return ""
    if _contains_chinese(text) and not _contains_latin(text):
        return text

    cache = _load_translation_cache()
    cached = cache.get(text)
    if cached:
        return cached

    file_dict = _load_file_dict()
    file_cached = file_dict.get(text)
    if file_cached:
        _write_translation_cache_pair(text, file_cached)
        return file_cached

    translated = _translate_with_baidu_and_cache(text)
    return translated or ""


def _normalize_categories(categories: Any) -> List[dict]:
    if not isinstance(categories, list):
        return []
    out = [item for item in categories if isinstance(item, dict) and item.get("category_name")]
    out.sort(key=lambda item: int(item.get("level") or 0))
    return out


def _build_category_struct(categories: List[dict]) -> Dict[str, Any]:
    raw_names = [str(item.get("category_name") or "").strip() for item in categories if item.get("category_name")]
    names = [localize_category_path(name) for name in raw_names if name]
    info: Dict[str, Any] = {}
    for index, name in enumerate(names, start=1):
        info[f"商品类目{index}"] = name
    info["细分类目"] = names[-1] if names else ""
    info["类目路径"] = "/".join(names)
    info["原始类目路径"] = "/".join(raw_names)
    return info


def merge_product_info(base: Dict[str, Any], new: Dict[str, Any]) -> Dict[str, Any]:
    if not base:
        base = {}
    for key, value in new.items():
        if key not in base or base.get(key) in (None, "", 0, "0"):
            base[key] = value
    return base


def truthy_flag(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return int(value) != 0
    text = str(value).strip().lower()
    return text in {"true", "1", "yes", "y", "on"}


def first_nonempty_value(*values: Any) -> Any:
    for value in values:
        if value is None:
            continue
        if isinstance(value, str) and not value.strip():
            continue
        if isinstance(value, (list, dict)) and not value:
            continue
        return value
    return ""


def first_url_value(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        for item in value:
            url = first_url_value(item)
            if url:
                return url
    if isinstance(value, dict):
        for key in ("urlList", "url_list", "UrlList", "url", "Url"):
            url = first_url_value(value.get(key))
            if url:
                return url
    return ""


def safe_len(value: Any) -> int:
    if isinstance(value, (list, tuple, dict, set)):
        return len(value)
    return 0


def collect_product_infos(obj: Any, out: Dict[str, Dict[str, Any]]) -> None:
    if isinstance(obj, dict):
        if "product_id" in obj:
            product_id = obj.get("product_id")
            if product_id is not None:
                pid = str(product_id)
                product_name = str(first_nonempty_value(obj.get("title"), obj.get("elastic_title")))
                info = {
                    "商品编号": pid,
                    "商品名称": product_name,
                    "商品名称翻译": localize_product_name(product_name),
                    "商品图片链接": first_nonempty_value(
                        obj.get("cover_url"),
                        first_url_value(obj.get("img_url")),
                        first_url_value(obj.get("cover")),
                        first_url_value(obj.get("img")),
                    ),
                    "商品链接": str(first_nonempty_value(obj.get("seo_url"), obj.get("detail_url"), obj.get("short_url"), obj.get("final_url"))),
                    "卖家ID": str(first_nonempty_value(obj.get("seller_id"))),
                    "SKU数量": safe_len(obj.get("skus")),
                    **_build_category_struct(_normalize_categories(obj.get("categories"))),
                }
                out[pid] = merge_product_info(out.get(pid, {}), info)
        for value in obj.values():
            collect_product_infos(value, out)
        return

    if isinstance(obj, list):
        for value in obj:
            collect_product_infos(value, out)
        return

    if isinstance(obj, str):
        parsed = try_json_load(obj)
        if parsed is not None:
            collect_product_infos(parsed, out)


def extract_pid_from_item(item: Dict[str, Any]) -> List[Dict[str, Any]]:
    pid_info_map: Dict[str, Dict[str, Any]] = {}
    collect_product_infos(item.get("anchors") or [], pid_info_map)
    items = list(pid_info_map.values())
    items.sort(key=lambda value: (value.get("类目路径", ""), value.get("商品编号", "")))
    return items


def build_pid_summary(pid_items: List[Dict[str, Any]]) -> Dict[str, str]:
    pids: List[str] = []
    product_names: List[str] = []
    product_name_translations: List[str] = []
    product_images: List[str] = []
    product_links: List[str] = []
    seller_ids: List[str] = []
    sku_counts: List[str] = []
    top_level_categories: List[str] = []
    category_paths: List[str] = []
    for pid in pid_items:
        product_id = str(pid.get("商品编号") or "").strip()
        product_name = str(pid.get("商品名称") or "").strip()
        product_name_translation = str(pid.get("商品名称翻译") or "").strip()
        product_image = str(pid.get("商品图片链接") or "").strip()
        product_link = str(pid.get("商品链接") or "").strip()
        seller_id = str(pid.get("卖家ID") or "").strip()
        sku_count = str(pid.get("SKU数量") or "").strip()
        top_category = localize_category_path(pid.get("商品类目1"))
        category_path = localize_category_path(pid.get("类目路径"))
        if product_id and product_id not in pids:
            pids.append(product_id)
        if product_name and product_name not in product_names:
            product_names.append(product_name)
        if product_name_translation and product_name_translation not in product_name_translations:
            product_name_translations.append(product_name_translation)
        if product_image and product_image not in product_images:
            product_images.append(product_image)
        if product_link and product_link not in product_links:
            product_links.append(product_link)
        if seller_id and seller_id not in seller_ids:
            seller_ids.append(seller_id)
        if sku_count and sku_count not in sku_counts:
            sku_counts.append(sku_count)
        if top_category and top_category not in top_level_categories:
            top_level_categories.append(top_category)
        if category_path and category_path not in category_paths:
            category_paths.append(category_path)
    return {
        "带货商品编号": " | ".join(pids),
        "商品名称汇总": " | ".join(product_names),
        "商品名称翻译汇总": " | ".join(product_name_translations),
        "商品图片链接汇总": " | ".join(product_images),
        "商品链接汇总": " | ".join(product_links),
        "卖家ID汇总": " | ".join(seller_ids),
        "SKU数量汇总": " | ".join(sku_counts),
        "商品类目汇总": localize_category_summary(" | ".join(top_level_categories)),
        "商品类目路径汇总": localize_category_summary(" | ".join(category_paths)),
    }


_PRODUCT_FETCHER: Any = None
_PRODUCT_FETCHER_LOAD_ERROR = ""
_PRODUCT_INFO_CACHE: Dict[tuple[str, str], Dict[str, Any]] = {}
_PRODUCT_INFO_CACHE_LOCK = threading.Lock()
_PRODUCT_FETCHER_LOCK = threading.Lock()


def _load_product_fetcher() -> Any:
    global _PRODUCT_FETCHER, _PRODUCT_FETCHER_LOAD_ERROR
    with _PRODUCT_FETCHER_LOCK:
        if _PRODUCT_FETCHER is not None:
            return _PRODUCT_FETCHER
        if _PRODUCT_FETCHER_LOAD_ERROR:
            raise RuntimeError(_PRODUCT_FETCHER_LOAD_ERROR)

        product_script = BASE_DIR / "2.py"
        if not product_script.exists():
            _PRODUCT_FETCHER_LOAD_ERROR = f"商品抓取脚本不存在: {product_script}"
            raise RuntimeError(_PRODUCT_FETCHER_LOAD_ERROR)

        try:
            spec = importlib.util.spec_from_file_location("kalodata_product_fetcher", product_script)
            if spec is None or spec.loader is None:
                raise RuntimeError("无法加载商品抓取脚本")
            module = importlib.util.module_from_spec(spec)
            sys.modules["kalodata_product_fetcher"] = module
            spec.loader.exec_module(module)
            if not hasattr(module, "fetch_single"):
                raise RuntimeError("2.py 缺少 fetch_single(pid, country) 函数")
            _PRODUCT_FETCHER = module.fetch_single
            return _PRODUCT_FETCHER
        except Exception as exc:
            _PRODUCT_FETCHER_LOAD_ERROR = f"{type(exc).__name__}: {exc}"
            raise RuntimeError(_PRODUCT_FETCHER_LOAD_ERROR) from exc


def fetch_product_info_by_pid(pid: str, country: str = "MX") -> Dict[str, Any]:
    product_id = str(pid or "").strip()
    if not product_id:
        return {}

    product_country = str(country or "MX").strip().upper() or "MX"
    cache_key = (product_country, product_id)
    with _PRODUCT_INFO_CACHE_LOCK:
        cached = _PRODUCT_INFO_CACHE.get(cache_key)
    if cached is not None:
        return dict(cached)

    try:
        fetcher = _load_product_fetcher()
        raw = fetcher(product_id, product_country)
        info = {
            "商品查询地区": raw.get("country", product_country),
            "商品店铺": raw.get("store", ""),
            "商品评分": raw.get("rating", ""),
            "商品昨日销量": raw.get("yesterday_sale", ""),
            "商品信息抓取状态": "成功",
        }
    except Exception as exc:
        info = {
            "商品查询地区": product_country,
            "商品店铺": "",
            "商品评分": "",
            "商品昨日销量": "",
            "商品信息抓取状态": "失败",
            "商品信息抓取错误": f"{type(exc).__name__}: {exc}",
        }

    with _PRODUCT_INFO_CACHE_LOCK:
        _PRODUCT_INFO_CACHE[cache_key] = dict(info)
    return info


def product_info_score(info: Dict[str, Any]) -> int:
    if not info or info.get("商品信息抓取状态") != "成功":
        return -10

    score = 1
    store = str(info.get("商品店铺") or "").strip()
    rating = str(info.get("商品评分") or "").strip()
    sale = str(info.get("商品昨日销量") or "").strip()
    if store and store != "未知":
        score += 4
    if rating and rating != "暂无评分":
        score += 2
    if sale and sale not in {"0", "0.0", "未知"}:
        score += 2
    return score


def collect_product_ids_from_pid_items(pid_items_list: Iterable[List[Dict[str, Any]]]) -> List[str]:
    product_ids: List[str] = []
    for pid_items in pid_items_list:
        for item in pid_items:
            product_id = str(item.get("商品编号") or "").strip()
            if product_id and product_id not in product_ids:
                product_ids.append(product_id)
    return product_ids


def detect_account_product_country(product_ids: List[str], *, max_probe_pids: int = 1) -> tuple[str, str]:
    if not product_ids:
        return "MX", "无 PID，默认 MX"

    best_country = "MX"
    best_score = -999
    best_pid = ""
    details: List[str] = []
    probe_pids = product_ids[: max(1, int(max_probe_pids or 1))]
    for product_id in probe_pids:
        for country in ("US", "MX"):
            info = fetch_product_info_by_pid(product_id, country)
            score = product_info_score(info)
            details.append(f"{product_id}/{country}={score}")
            if score > best_score:
                best_country = country
                best_score = score
                best_pid = product_id
        if best_score > 0:
            break

    if best_score > 0:
        reason = f"自动识别 {best_country}，依据 PID {best_pid}，评分 {best_score}（{'; '.join(details)}）"
        return best_country, reason
    return "MX", f"无法自动识别，默认 MX（{'; '.join(details)}）"


def fetch_product_info_map(
    product_ids: List[str],
    *,
    country: str,
    max_workers: int = 5,
) -> Dict[str, Dict[str, Any]]:
    product_info_map: Dict[str, Dict[str, Any]] = {}
    if not product_ids:
        return product_info_map

    worker_count = max(1, min(int(max_workers or 1), len(product_ids), 5))
    with ThreadPoolExecutor(max_workers=worker_count) as executor:
        future_map = {
            executor.submit(fetch_product_info_by_pid, product_id, country): product_id
            for product_id in product_ids
        }
        for future in as_completed(future_map):
            product_id = future_map[future]
            try:
                product_info_map[product_id] = future.result()
            except Exception as exc:
                product_info_map[product_id] = {
                    "商品查询地区": str(country or "MX").upper(),
                    "商品店铺": "",
                    "商品评分": "",
                    "商品昨日销量": "",
                    "商品信息抓取状态": "失败",
                    "商品信息抓取错误": f"{type(exc).__name__}: {exc}",
                }
    return product_info_map


def apply_product_info_to_pid_items(
    pid_items: List[Dict[str, Any]],
    product_info_map: Dict[str, Dict[str, Any]],
) -> List[Dict[str, Any]]:
    for item in pid_items:
        product_id = str(item.get("商品编号") or "").strip()
        if product_id and product_id in product_info_map:
            item.update(product_info_map[product_id])
    return pid_items


def build_product_info_summary(pid_items: List[Dict[str, Any]]) -> Dict[str, str]:
    stores: List[str] = []
    ratings: List[str] = []
    yesterday_sales: List[str] = []
    statuses: List[str] = []
    errors: List[str] = []
    for item in pid_items:
        store = str(item.get("商品店铺") or "").strip()
        rating = str(item.get("商品评分") or "").strip()
        sale = str(item.get("商品昨日销量") or "").strip()
        status = str(item.get("商品信息抓取状态") or "").strip()
        error = str(item.get("商品信息抓取错误") or "").strip()
        if store and store not in stores:
            stores.append(store)
        if rating and rating not in ratings:
            ratings.append(rating)
        if sale and sale not in yesterday_sales:
            yesterday_sales.append(sale)
        if status and status not in statuses:
            statuses.append(status)
        if error and error not in errors:
            errors.append(error)
    return {
        "商品店铺汇总": " | ".join(stores),
        "商品评分汇总": " | ".join(ratings),
        "商品昨日销量汇总": " | ".join(yesterday_sales),
        "商品信息抓取状态汇总": " | ".join(statuses),
        "商品信息抓取错误汇总": " | ".join(errors),
    }


def _fetch_creator_items(
    *,
    session: Any,
    profile_url: str,
    cookie: str,
    sec_uid: str,
    video_limit: int,
    verify_fp: str,
    request_profile: Dict[str, str],
    handle: str,
    verbose: bool = True,
) -> Dict[str, Any]:
    merged_items: List[Dict[str, Any]] = []
    error_message = ""
    api_status_code = None
    cursor: Optional[int] = None
    page_num = 0
    has_more_previous = True
    seen_ids: set[str] = set()

    api_headers = {
        "User-Agent": TARGET_UA,
        "Accept": "*/*",
        "Accept-Language": request_profile["accept_language"],
        "Referer": profile_url,
        "Sec-Fetch-Site": "same-origin",
        "Sec-Fetch-Mode": "cors",
        "Sec-Fetch-Dest": "empty",
        "sec-ch-ua": '"Not(A:Brand";v="99", "Microsoft Edge";v="146", "Chromium";v="146"',
        "sec-ch-ua-mobile": "?0",
        "sec-ch-ua-platform": '"Windows"',
    }
    if cookie:
        api_headers["Cookie"] = cookie

    while len(merged_items) < video_limit and has_more_previous:
        page_num += 1
        page_size = min(15, max(1, video_limit - len(merged_items)))
        params = build_creator_item_list_params(
            sec_uid=sec_uid,
            count=page_size,
            cursor=cursor,
            verify_fp=verify_fp,
            app_language=request_profile["app_language"],
            browser_language=request_profile["browser_language"],
            language=request_profile["language"],
            priority_region=request_profile["priority_region"],
            region=request_profile["region"],
            tz_name=request_profile["tz_name"],
            webcast_language=request_profile["webcast_language"],
        )
        current_cursor = int(params["cursor"])
        api_url = "https://www.tiktok.com/api/creator/item_list/?" + urllib.parse.urlencode(params)

        try:
            api_resp = session.get(api_url, headers=api_headers, timeout=30)
            api_status_code = api_resp.status_code
            if not api_resp.text.strip():
                error_message = (
                    f"creator/item_list 第 {page_num} 页返回空响应。"
                    f"status={api_resp.status_code}, content-length={api_resp.headers.get('content-length', '')}"
                )
                break

            try:
                data = api_resp.json()
            except Exception:
                error_message = f"第 {page_num} 页返回的不是 JSON，内容片段: {api_resp.text[:300]}"
                break

            item_list = data.get("itemList")
            status_code = data.get("statusCode", data.get("status_code"))
            if status_code not in (0, "0") or not isinstance(item_list, list):
                error_message = (
                    f"第 {page_num} 页业务状态异常。statusCode={status_code} "
                    f"status_msg={data.get('status_msg')} keys={list(data.keys())[:8]}"
                )
                break

            page_items = [item for item in item_list if isinstance(item, dict)]
            if not page_items:
                break

            added = 0
            for item in page_items:
                item_id = str(item.get("id") or item.get("itemId") or "")
                if not item_id or item_id in seen_ids:
                    continue
                seen_ids.add(item_id)
                merged_items.append(item)
                added += 1
                if len(merged_items) >= video_limit:
                    break

            if verbose:
                print(f"[{handle}] 参数方案 {request_profile['profile_name']} 第 {page_num} 页抓到 {added} 条，累计 {len(merged_items)} 条。")

            has_more_previous = bool(data.get("hasMorePrevious"))
            if len(merged_items) >= video_limit or not has_more_previous:
                break

            next_cursor = None
            try:
                next_cursor = int(float(page_items[-1].get("createTime")) * 1000)
            except Exception:
                next_cursor = None
            cursor = current_cursor - 7 * 86_400_000 if not next_cursor or next_cursor == current_cursor else next_cursor

        except Exception as exc:
            error_message = f"第 {page_num} 页网络请求异常: {exc}"
            break

    return {
        "items": merged_items,
        "error_message": error_message,
        "api_status_code": api_status_code,
        "request_profile": request_profile,
    }


def scrape_profile(
    handle: str,
    video_limit: int = 20,
    *,
    include_raw: bool = False,
    verbose: bool = True,
    fetch_product_info: bool = True,
    product_country: str = "AUTO",
) -> Dict[str, Any]:
    normalized_handle = normalize_handle(handle)
    if not normalized_handle:
        raise ValueError(f"无效的 TikTok handle 或主页链接: {handle!r}")

    video_limit = max(1, min(500, int(video_limit)))
    profile_url = f"https://www.tiktok.com/@{normalized_handle}"
    proxies = resolve_proxies()
    request_profiles = build_request_profiles()
    if verbose:
        print(f"[{normalized_handle}] 正在获取主页初始化参数...")

    html = ""
    last_profile_error = ""
    selected_profile_session: Any = None
    selected_profile_cookie = ""
    profile_sessions: Dict[str, Any] = {}
    profile_cookies: Dict[str, str] = {}

    for header_profile in request_profiles:
        current_cookie = resolve_cookie(request_profile_region(header_profile))
        profile_cookies[header_profile["profile_name"]] = current_cookie
        session = create_tiktok_session(proxies)
        profile_sessions[header_profile["profile_name"]] = session
        headers = build_profile_headers(current_cookie, accept_language=header_profile["accept_language"])
        try:
            response = session.get(profile_url, headers=headers, timeout=30)
            html = response.text
            last_profile_error = f"主页 HTTP {response.status_code}"
        except Exception as exc:
            last_profile_error = f"请求主页异常: {exc}"
            continue

        author_info = parse_author_info_from_html(html)
        user_probe = (author_info or {}).get("user") or {}
        if user_probe.get("secUid"):
            selected_profile_session = session
            selected_profile_cookie = current_cookie
            break
    else:
        if not html:
            raise RuntimeError(f"{last_profile_error or '请求主页失败'} | 当前代理: {proxies or '直连'}")

    author_info = parse_author_info_from_html(html)
    user = author_info.get("user") or {}
    stats = author_info.get("stats") or {}
    uid = user.get("id", "")
    sec_uid = user.get("secUid", "")

    author = {
        "作者账号": user.get("uniqueId") or normalized_handle,
        "作者昵称": user.get("nickname") or "",
        "作者签名": user.get("signature") or "",
        "作者主页链接": profile_url,
        "作者唯一编号": uid,
        "作者secUid": sec_uid,
        "注册时间(编号推算)": estimate_register_time_from_uid(uid),
        "作者粉丝数": safe_int(stats.get("followerCount")),
        "作者关注数": safe_int(stats.get("followingCount")),
        "作者获赞数": safe_int(stats.get("heartCount")),
        "作者总视频数": safe_int(stats.get("videoCount")),
    }

    if not sec_uid:
        return {
            "主页链接": profile_url,
            "作者信息": author,
            "抓取视频数": 0,
            "视频列表": [],
            "错误信息": "无法从主页提取 secUid。请检查 Cookie/代理是否有效，或主页是否触发了挑战页。",
            "调试信息": {
                "主页请求状态": last_profile_error,
                "已启用代理": "是" if proxies else "否",
                "实际代理": proxies or "直连",
                "Cookie已配置": "是" if bool(resolve_cookie()) else "否",
            },
        }

    if verbose:
        print(f"[{normalized_handle}] 成功获取 secUid，准备抓取最多 {video_limit} 条视频...")

    merged_items: List[Dict[str, Any]] = []
    error_message = ""
    api_status_code = None
    used_request_profile = request_profiles[0]
    last_attempt: Dict[str, Any] = {}

    for request_profile in request_profiles:
        profile_name = request_profile["profile_name"]
        current_cookie = profile_cookies.get(profile_name, "")
        session = profile_sessions.get(profile_name)
        if session is None:
            current_cookie = resolve_cookie(request_profile_region(request_profile))
            session = create_tiktok_session(proxies)
            profile_cookies[profile_name] = current_cookie
            profile_sessions[profile_name] = session
            try:
                bootstrap_headers = build_profile_headers(current_cookie, accept_language=request_profile["accept_language"])
                session.get(profile_url, headers=bootstrap_headers, timeout=30)
            except Exception:
                pass

        verify_fp = (
            extract_cookie_value(current_cookie, "s_v_web_id")
            or get_session_cookie_value(session, "s_v_web_id")
            or get_session_cookie_value(selected_profile_session, "s_v_web_id")
            or extract_cookie_value(selected_profile_cookie, "s_v_web_id")
        )
        attempt = _fetch_creator_items(
            session=session,
            profile_url=profile_url,
            cookie=current_cookie,
            sec_uid=sec_uid,
            video_limit=video_limit,
            verify_fp=verify_fp,
            request_profile=request_profile,
            handle=normalized_handle,
            verbose=verbose,
        )
        last_attempt = attempt
        api_status_code = attempt.get("api_status_code")
        used_request_profile = request_profile
        error_message = attempt.get("error_message", "")
        if attempt.get("items"):
            merged_items = attempt["items"]
            break
        if verbose:
            print(f"[{normalized_handle}] 参数方案 {profile_name} 未取到视频，继续尝试下一个地区方案...")

    if not merged_items and last_attempt:
        error_message = last_attempt.get("error_message", error_message)

    requested_product_country = str(product_country or "AUTO").strip().upper() or "AUTO"
    extracted_pid_items_by_item_id: Dict[str, List[Dict[str, Any]]] = {}
    for item in merged_items:
        item_id = str(item.get("id") or item.get("itemId") or "")
        extracted_pid_items_by_item_id[item_id] = extract_pid_from_item(item)

    account_product_country = requested_product_country
    product_country_reason = "未启用商品信息抓取"
    product_info_map: Dict[str, Dict[str, Any]] = {}
    if fetch_product_info:
        all_product_ids = collect_product_ids_from_pid_items(extracted_pid_items_by_item_id.values())
        if requested_product_country == "AUTO":
            account_product_country, product_country_reason = detect_account_product_country(all_product_ids)
        else:
            product_country_reason = f"命令行指定 {requested_product_country}"
        if verbose and all_product_ids:
            print(f"[{normalized_handle}] 商品国家: {account_product_country}，PID 去重 {len(all_product_ids)} 个，开始批量查询商品信息...")
        product_info_map = fetch_product_info_map(all_product_ids, country=account_product_country)
    else:
        account_product_country = ""

    videos: List[Dict[str, Any]] = []
    author_handle = author.get("作者账号") or normalized_handle
    for index, item in enumerate(merged_items, start=1):
        item_id = str(item.get("id") or item.get("itemId") or "")
        item_stats = item.get("stats") or item.get("statsV2") or {}
        video_info = item.get("video") or {}
        pid_items = extracted_pid_items_by_item_id.get(item_id, [])
        if fetch_product_info:
            pid_items = apply_product_info_to_pid_items(pid_items, product_info_map)
        pid_summary = build_pid_summary(pid_items)
        product_info_summary = build_product_info_summary(pid_items)
        is_ad_raw = get_first_existing(item, "isAd", "is_ad")
        vq_score_raw = get_first_existing(video_info, "VQScore", "vqScore", "vq_score")
        category_type_raw = get_first_existing(item, "CategoryType", "categoryType", "category_type")
        diversification_id_raw = get_first_existing(item, "diversificationId", "diversification_id")

        is_aigc = bool(item.get("AIGCDescription", ""))
        anchors = item.get("anchors") if isinstance(item.get("anchors"), list) else []
        is_ec_video_raw = get_first_existing(item, "isECVideo", "is_ec_video")
        is_ec_video = truthy_flag(is_ec_video_raw)
        has_ec_video_field = is_ec_video_raw is not None
        anchor_count = len(anchors)
        product_count = len(pid_items)
        has_shop_window = is_ec_video or product_count > 0
        shop_window_basis = []
        if is_ec_video:
            shop_window_basis.append("isECVideo")
        if product_count > 0:
            shop_window_basis.append("商品锚点")

        video_row = {
            "序号": index,
            "视频编号": item_id,
            "视频链接": f"https://www.tiktok.com/@{author_handle}/video/{item_id}",
            "视频文案": item.get("desc") or "",
            "封面链接": get_first_existing(video_info, "cover", "originCover", "dynamicCover") or "",
            "时长秒": safe_metric_int(video_info.get("duration")),
            "发布日期": ts_to_str(item.get("createTime") or item.get("create_time")),
            "播放量": safe_metric_int(get_first_existing(item_stats, "playCount", "play_count")),
            "点赞量": safe_metric_int(get_first_existing(item_stats, "diggCount", "digg_count")),
            "评论数": safe_metric_int(get_first_existing(item_stats, "commentCount", "comment_count")),
            "分享数": safe_metric_int(get_first_existing(item_stats, "shareCount", "share_count")),
            "收藏数": safe_metric_int(get_first_existing(item_stats, "collectCount", "collect_count", "collectCnt", "collect_cnt")),
            "是否投流": bool_to_zh_yes_no(is_ad_raw),
            "是否AIGC": bool_to_zh_yes_no(is_aigc),
            "视频质量得分": safe_metric_float(vq_score_raw),
            "视频大类目": map_category_name(category_type_raw, CATEGORY_MAP),
            "视频小类目": map_category_name(diversification_id_raw, DIVERSIFICATION_MAP),
            "是否带橱窗": bool_to_zh_yes_no(has_shop_window),
            "接口返回isECVideo": bool_to_zh_yes_no(has_ec_video_field),
            "isECVideo值": bool_to_zh_yes_no(is_ec_video),
            "橱窗判断依据": " | ".join(shop_window_basis),
            "锚点数量": anchor_count,
            "商品数量": product_count,
            "带货商品编号": pid_summary["带货商品编号"],
            "商品名称汇总": pid_summary["商品名称汇总"],
            "商品名称翻译汇总": pid_summary["商品名称翻译汇总"],
            "商品图片链接汇总": pid_summary["商品图片链接汇总"],
            "商品链接汇总": pid_summary["商品链接汇总"],
            "卖家ID汇总": pid_summary["卖家ID汇总"],
            "SKU数量汇总": pid_summary["SKU数量汇总"],
            "商品类目汇总": pid_summary["商品类目汇总"],
            "商品类目路径汇总": pid_summary["商品类目路径汇总"],
            "商品明细": pid_items,
        }
        video_row.update(product_info_summary)
        if include_raw:
            video_row["原始item"] = item
        videos.append(video_row)

    used_profile_cookie = profile_cookies.get(used_request_profile.get("profile_name", ""), "")
    result = {
        "主页链接": profile_url,
        "作者信息": author,
        "抓取视频数": len(videos),
        "视频列表": videos,
        "调试信息": {
            "接口名称": "创作者视频列表接口",
            "接口状态码": api_status_code,
            "已启用代理": "是" if proxies else "否",
            "实际代理": proxies or "直连",
            "Cookie已配置": "是" if bool(used_profile_cookie) else "否",
            "本次命中的参数方案": used_request_profile.get("profile_name"),
            "本次region": used_request_profile.get("region"),
            "本次language": used_request_profile.get("language"),
            "本次browser_language": used_request_profile.get("browser_language"),
            "本次tz_name": used_request_profile.get("tz_name"),
            "本账号商品查询国家": account_product_country or "",
            "商品国家识别依据": product_country_reason,
        },
    }
    if error_message:
        result["错误信息"] = error_message
        if verbose:
            print(f"[{normalized_handle}] 请求未完全成功: {error_message}")
    return result


def scrape_profiles(
    handles: List[str],
    video_limit: int = 20,
    *,
    include_raw: bool = False,
    verbose: bool = True,
    concurrency: int = 5,
    fetch_product_info: bool = True,
    product_country: str = "AUTO",
) -> List[Dict[str, Any]]:
    concurrency = max(1, int(concurrency))
    if concurrency > 1:
        normalized_handles = [
            (raw_handle, handle)
            for raw_handle in handles
            if (handle := normalize_handle(raw_handle))
        ]
        if not normalized_handles:
            return []

        def scrape_one(raw_handle: str, handle: str) -> Dict[str, Any]:
            try:
                return scrape_profile(
                    handle,
                    video_limit=video_limit,
                    include_raw=include_raw,
                    verbose=verbose,
                    fetch_product_info=fetch_product_info,
                    product_country=product_country,
                )
            except Exception as exc:
                return {"handle": raw_handle, "抓取视频数": 0, "视频列表": [], "错误信息": f"{type(exc).__name__}: {exc}"}

        concurrency = min(concurrency, len(normalized_handles))
        ordered_results: List[Optional[Dict[str, Any]]] = [None] * len(normalized_handles)
        with ThreadPoolExecutor(max_workers=concurrency) as executor:
            future_map = {
                executor.submit(scrape_one, raw_handle, handle): index
                for index, (raw_handle, handle) in enumerate(normalized_handles)
            }
            for future in as_completed(future_map):
                ordered_results[future_map[future]] = future.result()
        return [result for result in ordered_results if result is not None]

    results: List[Dict[str, Any]] = []
    for raw_handle in handles:
        handle = normalize_handle(raw_handle)
        if not handle:
            continue
        try:
            results.append(
                scrape_profile(
                    handle,
                    video_limit=video_limit,
                    include_raw=include_raw,
                    verbose=verbose,
                    fetch_product_info=fetch_product_info,
                    product_country=product_country,
                )
            )
        except Exception as exc:
            results.append({"handle": raw_handle, "抓取视频数": 0, "视频列表": [], "错误信息": f"{type(exc).__name__}: {exc}"})
    return results


def _read_handles_file(path: str) -> List[str]:
    if not path:
        return []
    return parse_handles_text(Path(path).read_text(encoding="utf-8", errors="ignore"))


def _prompt_handles() -> List[str]:
    while True:
        raw = input("请输入 TikTok 账号名称或主页链接，多个账号用空格/逗号分隔：").strip()
        handles = parse_handles_text(raw)
        if handles:
            return handles
        print("没有识别到有效账号，请重新输入。")


def _prompt_video_limit(default: int = 20) -> int:
    while True:
        raw = input(f"请输入每个账号要抓取的视频条数 1-500（直接回车默认 {default}）：").strip()
        if not raw:
            return max(1, min(500, int(default)))
        try:
            return max(1, min(500, int(raw)))
        except ValueError:
            print("请输入数字，例如 20。")


def _prompt_product_country(default: str = "AUTO") -> str:
    choices = {
        "1": ("AUTO", "自动识别"),
        "2": ("MX", "墨西哥"),
        "3": ("US", "美国"),
    }
    print("\n请选择商品查询国家:")
    for key, (code, label) in choices.items():
        print(f"  {key}. {label} ({code})")
    while True:
        raw = input(f"请输入序号或国家代码（直接回车默认 {default}）：").strip().upper()
        if not raw:
            return default
        if raw in choices:
            return choices[raw][0]
        if raw in {"AUTO", "MX", "US"}:
            return raw
        print("输入无效，请输入 1、2、3、AUTO、MX 或 US")


def _default_output_path(handles: List[str]) -> Path:
    handle_part = make_safe_filename("_".join(handles[:3]), "tiktok_accounts")
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return BASE_DIR / f"{handle_part}_videos_{timestamp}.json"


def _prompt_output_path(default_path: Path) -> Path:
    raw = input(f"输出 JSON 文件路径（直接回车：{default_path.name}）：").strip()
    return Path(raw).expanduser() if raw else default_path


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="TikTok 账号视频数据抓取单文件程序")
    parser.add_argument("handles", nargs="*", help="TikTok 账号名或主页链接，可传多个")
    parser.add_argument("--handles-file", default="", help="从文本文件读取账号，一行一个或用空格/逗号分隔")
    parser.add_argument("--limit", type=int, default=20, help="每个账号最多抓取多少条视频，范围 1-500")
    parser.add_argument("--output", default="", help="输出 JSON 文件路径；命令行模式不传则打印到屏幕")
    parser.add_argument("--include-raw", action="store_true", help="在每条视频里附带 TikTok 原始 item")
    parser.add_argument("--quiet", action="store_true", help="关闭抓取过程日志")
    parser.add_argument("--concurrency", type=int, default=5, help="并行抓取账号数，默认 5")
    parser.add_argument("--product-country", choices=["AUTO", "MX", "US"], default="AUTO", help="Kalodata 商品查询地区，默认 AUTO")
    parser.add_argument("--no-product-info", action="store_true", help="只抓 TikTok 视频和 PID，不调用 2.py 查询商品信息")
    args = parser.parse_args(argv)

    interactive = not args.handles and not args.handles_file
    if interactive:
        print("TikTok 账号视频数据抓取")
        handles = _prompt_handles()
        video_limit = _prompt_video_limit(args.limit)
        product_country = _prompt_product_country(args.product_country) if not args.no_product_info else ""
        output_path: Optional[Path] = _prompt_output_path(_default_output_path(handles))
    else:
        handles = parse_handles_text(" ".join(args.handles))
        handles.extend(handle for handle in _read_handles_file(args.handles_file) if handle not in handles)
        video_limit = args.limit
        product_country = args.product_country
        output_path = Path(args.output).expanduser() if args.output else None

    if not handles:
        parser.error("请提供至少一个 TikTok 账号名或主页链接")

    results = scrape_profiles(
        handles,
        video_limit=video_limit,
        include_raw=args.include_raw,
        verbose=not args.quiet,
        concurrency=args.concurrency,
        fetch_product_info=not args.no_product_info,
        product_country=product_country,
    )
    payload = {"结果列表": results}
    if output_path:
        save_json(output_path, payload)
        if not args.quiet:
            print(f"已保存：{output_path.resolve()}")
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
