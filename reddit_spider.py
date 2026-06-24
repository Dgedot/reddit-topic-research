import argparse
import base64
import json
import os
import re
import sys
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import requests


REDDIT_TOKEN_URL = "https://www.reddit.com/api/v1/access_token"
REDDIT_SEARCH_URL = "https://oauth.reddit.com/search"
DEFAULT_LLM_BASE_URL = "https://api.lmuai.com/v1"
DEFAULT_OUTPUT_PATH = "reddit_topic_research_report.md"
DEFAULT_RAW_DATA_PATH = "reddit_research_evidence.json"
DEFAULT_PROXY_URL = "http://127.0.0.1:7892"
DEFAULT_USER_AGENT = "windows:redditdata-topic-research:v1.0"
DEFAULT_MODEL = "gpt-4o-mini"
REQUEST_TIMEOUT = 30
MAX_CONTENT_CHARS = 1600

DEFAULT_QUERIES = [
    '"is there a tool to"',
    '"is there a website that"',
    '"does anyone know a tool"',
    '"looking for a tool"',
    '"how do you automate"',
    '"I hate manually"',
    '"wish there was a way"',
    '"any software that can"',
]

DEFAULT_SUBREDDITS = [
    "SaaS",
    "Entrepreneur",
    "smallbusiness",
    "productivity",
    "freelance",
    "marketing",
    "sales",
    "webdev",
    "NoCode",
    "DataEngineering",
    "analytics",
]

PAIN_PATTERNS = [
    r"\bmanual(ly)?\b",
    r"\btedious\b",
    r"\bannoying\b",
    r"\bfrustrat(ed|ing)\b",
    r"\btime[- ]consuming\b",
    r"\bwaste(s|d)? time\b",
    r"\bspreadsheet\b",
    r"\bcopy(ing)? and paste\b",
    r"\brepetitive\b",
    r"\bautomate\b",
    r"\bworkflow\b",
    r"\bclient(s)?\b",
    r"\binvoice(s)?\b",
    r"\breport(s|ing)?\b",
    r"\bexport\b",
    r"\bintegration\b",
    r"\bCRM\b",
    r"\bAPI\b",
    r"\btool\b",
    r"\bsoftware\b",
]

STOPWORDS = {
    "about",
    "after",
    "again",
    "anyone",
    "because",
    "before",
    "being",
    "could",
    "does",
    "doing",
    "from",
    "have",
    "help",
    "into",
    "just",
    "like",
    "looking",
    "make",
    "need",
    "reddit",
    "should",
    "that",
    "their",
    "there",
    "these",
    "thing",
    "this",
    "tool",
    "using",
    "want",
    "what",
    "when",
    "where",
    "which",
    "with",
    "work",
    "would",
    "your",
}


def load_dotenv(path: str = ".env") -> None:
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as file:
        for line in file:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            os.environ.setdefault(key, value)


@dataclass
class RedditPost:
    id: str
    title: str
    subreddit: str
    ups: int
    num_comments: int
    created_utc: int
    created_date: str
    content: str
    permalink: str
    query: str
    score: float = 0.0
    pain_hits: int = 0
    recency_days: int = 0


@dataclass
class TopicCandidate:
    topic: str
    evidence_post_ids: list[str]
    post_count: int
    total_ups: int
    total_comments: int
    average_score: float
    subreddits: list[str]


def build_proxies(proxy_url: str | None) -> dict[str, str] | None:
    if proxy_url is None:
        proxy_url = os.getenv("REDDIT_PROXY_URL", DEFAULT_PROXY_URL)
    if not proxy_url or proxy_url.lower() in {"none", "false", "off"}:
        return None
    return {"http": proxy_url, "https": proxy_url}


def build_session(proxy_url: str | None, user_agent: str) -> requests.Session:
    session = requests.Session()
    session.headers.update({"User-Agent": user_agent})
    proxies = build_proxies(proxy_url)
    if proxies:
        session.proxies.update(proxies)
    return session


def require_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"缺少环境变量: {name}")
    return value


def get_reddit_token(session: requests.Session) -> str:
    client_id = require_env("REDDIT_CLIENT_ID")
    client_secret = require_env("REDDIT_CLIENT_SECRET")
    credentials = base64.b64encode(f"{client_id}:{client_secret}".encode("utf-8"))
    response = session.post(
        REDDIT_TOKEN_URL,
        headers={
            "Authorization": f"Basic {credentials.decode('ascii')}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        data={"grant_type": "client_credentials"},
        timeout=REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    token = response.json().get("access_token")
    if not token:
        raise RuntimeError("Reddit OAuth 响应缺少 access_token。")
    return token


def parse_csv(value: str | None, defaults: list[str]) -> list[str]:
    if not value:
        return defaults
    items = [item.strip() for item in value.split(",") if item.strip()]
    return items or defaults


def build_search_terms(queries: list[str], subreddits: list[str]) -> list[str]:
    terms = []
    for query in queries:
        terms.append(query)
        for subreddit in subreddits:
            terms.append(f"subreddit:{subreddit} {query}")
    return terms


def fetch_search_page(
    session: requests.Session,
    token: str,
    query: str,
    limit: int,
    after: str | None = None,
) -> dict[str, Any]:
    response = session.get(
        REDDIT_SEARCH_URL,
        headers={"Authorization": f"Bearer {token}"},
        params={
            "q": query,
            "sort": "new",
            "t": "month",
            "limit": min(limit, 100),
            "after": after,
            "restrict_sr": "false",
            "include_over_18": "false",
        },
        timeout=REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    return response.json().get("data", {})


def normalize_post(child: dict[str, Any], query: str) -> RedditPost | None:
    data = child.get("data", {})
    post_id = data.get("id") or ""
    title = (data.get("title") or "").strip()
    content = (data.get("selftext") or "").strip()
    if not post_id or not title or not content:
        return None
    created_utc = int(data.get("created_utc") or 0)
    created_date = datetime.fromtimestamp(created_utc, UTC).date().isoformat()
    permalink = data.get("permalink") or ""
    return RedditPost(
        id=post_id,
        title=title,
        subreddit=data.get("subreddit_name_prefixed") or "",
        ups=int(data.get("ups") or 0),
        num_comments=int(data.get("num_comments") or 0),
        created_utc=created_utc,
        created_date=created_date,
        content=content[:MAX_CONTENT_CHARS],
        permalink=f"https://www.reddit.com{permalink}",
        query=query,
    )


def collect_recent_posts(
    session: requests.Session,
    token: str,
    search_terms: list[str],
    days: int,
    per_query_limit: int,
) -> list[RedditPost]:
    cutoff = datetime.now(UTC) - timedelta(days=days)
    posts_by_id: dict[str, RedditPost] = {}
    for query in search_terms:
        print(f"采集: {query}")
        after = None
        fetched = 0
        while fetched < per_query_limit:
            page = fetch_search_page(session, token, query, per_query_limit - fetched, after)
            children = page.get("children", [])
            if not children:
                break
            for child in children:
                post = normalize_post(child, query)
                if not post:
                    continue
                created = datetime.fromtimestamp(post.created_utc, UTC)
                if created < cutoff:
                    continue
                posts_by_id[post.id] = post
            fetched += len(children)
            after = page.get("after")
            if not after:
                break
    return list(posts_by_id.values())


def count_pain_hits(text: str) -> int:
    return sum(1 for pattern in PAIN_PATTERNS if re.search(pattern, text, re.I))


def score_posts(posts: list[RedditPost]) -> list[RedditPost]:
    now = datetime.now(UTC)
    for post in posts:
        text = f"{post.title}\n{post.content}"
        post.pain_hits = count_pain_hits(text)
        created = datetime.fromtimestamp(post.created_utc, UTC)
        post.recency_days = max(0, (now - created).days)
        engagement = post.ups * 1.0 + post.num_comments * 2.5
        recency_bonus = max(0.2, 1 - post.recency_days / 45)
        post.score = round((engagement + post.pain_hits * 8) * recency_bonus, 2)
    return sorted(posts, key=lambda item: item.score, reverse=True)


def tokenize(text: str) -> list[str]:
    tokens = re.findall(r"[a-zA-Z][a-zA-Z0-9_-]{2,}", text.lower())
    return [token for token in tokens if token not in STOPWORDS]


def key_terms(post: RedditPost, max_terms: int = 5) -> list[str]:
    counter = Counter(tokenize(f"{post.title} {post.content}"))
    return [term for term, _ in counter.most_common(max_terms)]


def build_topic_candidates(posts: list[RedditPost], max_topics: int) -> list[TopicCandidate]:
    term_to_posts: dict[str, list[RedditPost]] = {}
    for post in posts:
        for term in key_terms(post):
            term_to_posts.setdefault(term, []).append(post)

    candidates = []
    for term, grouped_posts in term_to_posts.items():
        if len(grouped_posts) < 2:
            continue
        top_posts = sorted(grouped_posts, key=lambda item: item.score, reverse=True)[:6]
        candidates.append(
            TopicCandidate(
                topic=term,
                evidence_post_ids=[post.id for post in top_posts],
                post_count=len(grouped_posts),
                total_ups=sum(post.ups for post in grouped_posts),
                total_comments=sum(post.num_comments for post in grouped_posts),
                average_score=round(
                    sum(post.score for post in grouped_posts) / len(grouped_posts), 2
                ),
                subreddits=sorted({post.subreddit for post in grouped_posts})[:8],
            )
        )

    candidates.sort(
        key=lambda item: (
            item.post_count,
            item.total_comments,
            item.total_ups,
            item.average_score,
        ),
        reverse=True,
    )
    return candidates[:max_topics]


def build_research_payload(
    posts: list[RedditPost],
    candidates: list[TopicCandidate],
    days: int,
) -> dict[str, Any]:
    evidence_posts = sorted(posts, key=lambda item: item.score, reverse=True)[:80]
    evidence_by_id = {post.id: asdict(post) for post in evidence_posts}
    return {
        "research_window_days": days,
        "generated_at": datetime.now(UTC).isoformat(),
        "scoring_note": (
            "score = (ups + comments*2.5 + pain_keyword_hits*8) * recency_bonus. "
            "It is a prioritization heuristic, not proof of willingness to pay."
        ),
        "topic_candidates": [asdict(candidate) for candidate in candidates],
        "evidence_posts": evidence_by_id,
    }


def build_chat_url(base_url: str) -> str:
    return f"{base_url.rstrip('/')}/chat/completions"


def call_llm_analysis(payload: dict[str, Any], model: str, base_url: str) -> str:
    api_key = os.getenv("LMUAI_API_KEY") or os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("缺少环境变量: LMUAI_API_KEY 或 OPENAI_API_KEY")
    system_prompt = (
        "你是严谨的工具网站选题研究员。只能基于用户提供的 Reddit 证据做判断，"
        "不能编造帖子、数字、引用或市场事实。输出中文 Markdown。"
    )
    user_prompt = f"""请基于下面的真实 Reddit 数据，直接输出一份选题研究报告。

要求：
1. 只分析近 {payload["research_window_days"]} 天内的数据。
2. 提取 5-8 个有规律、有共鸣度、适合工具网站开发的话题。
3. 每个话题必须列出证据帖子 ID、链接、日期、subreddit、点赞数、评论数。
4. 说明痛点模式、用户场景、为什么可能有付费价值、MVP 建议、风险和验证动作。
5. 明确区分“数据支持的结论”和“需要进一步验证的假设”。
6. 不要输出 Prompt，不要泛泛而谈。

数据：
{json.dumps(payload, ensure_ascii=False)}
"""
    response = requests.post(
        build_chat_url(base_url),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.2,
        },
        timeout=REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    data = response.json()
    return data["choices"][0]["message"]["content"]


def write_json(path: str, data: dict[str, Any]) -> None:
    with open(path, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)


def parse_args() -> argparse.Namespace:
    load_dotenv()
    parser = argparse.ArgumentParser(
        description="从近期 Reddit 帖子中提取工具网站选题，并调用大模型生成研究报告。"
    )
    parser.add_argument("--days", type=int, default=30, help="只分析最近多少天的帖子")
    parser.add_argument("--per-query-limit", type=int, default=50, help="每个搜索词最多抓取数量")
    parser.add_argument("--max-topics", type=int, default=8, help="交给大模型分析的话题上限")
    parser.add_argument("--queries", default=None, help="逗号分隔的搜索语句；默认使用内置痛点语句")
    parser.add_argument("--subreddits", default=None, help="逗号分隔的 subreddit；默认使用内置列表")
    parser.add_argument("--output", default=DEFAULT_OUTPUT_PATH, help="Markdown 研究报告路径")
    parser.add_argument("--raw-output", default=DEFAULT_RAW_DATA_PATH, help="原始证据 JSON 路径")
    parser.add_argument("--proxy", default=None, help="代理地址；传 off 禁用代理")
    parser.add_argument("--user-agent", default=DEFAULT_USER_AGENT, help="Reddit User-Agent")
    parser.add_argument("--model", default=os.getenv("LLM_MODEL", DEFAULT_MODEL), help="大模型名称")
    parser.add_argument(
        "--llm-base-url",
        default=os.getenv("LLM_BASE_URL", DEFAULT_LLM_BASE_URL),
        help="OpenAI 兼容接口地址，灵眸 AI 默认使用 https://api.lmuai.com/v1",
    )
    parser.add_argument(
        "--skip-llm",
        action="store_true",
        help="只采集和打分，写出 JSON 证据，不生成最终研究报告",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.days <= 0:
        print("--days 必须大于 0。")
        return 2

    queries = parse_csv(args.queries, DEFAULT_QUERIES)
    subreddits = parse_csv(args.subreddits, DEFAULT_SUBREDDITS)
    search_terms = build_search_terms(queries, subreddits)

    try:
        session = build_session(args.proxy, args.user_agent)
        print(f"代理: {session.proxies.get('https') or '未使用代理'}")
        token = get_reddit_token(session)
        posts = collect_recent_posts(
            session=session,
            token=token,
            search_terms=search_terms,
            days=args.days,
            per_query_limit=args.per_query_limit,
        )
    except requests.RequestException as exc:
        print(f"Reddit 请求失败: {exc}")
        return 1
    except RuntimeError as exc:
        print(f"配置错误: {exc}")
        return 1

    scored_posts = score_posts(posts)
    candidates = build_topic_candidates(scored_posts, args.max_topics)
    payload = build_research_payload(scored_posts, candidates, args.days)
    write_json(args.raw_output, payload)
    print(f"采集到有效帖子: {len(scored_posts)}")
    print(f"候选话题: {len(candidates)}")
    print(f"证据 JSON 已写入: {args.raw_output}")

    if not scored_posts or not candidates:
        print("数据不足，未调用大模型。建议放宽查询词、扩大 subreddit 或增加天数。")
        return 1
    if args.skip_llm:
        print("已跳过大模型分析。")
        return 0

    try:
        report = call_llm_analysis(payload, args.model, args.llm_base_url)
    except requests.RequestException as exc:
        print(f"大模型请求失败: {exc}")
        return 1
    except (KeyError, RuntimeError) as exc:
        print(f"大模型配置或响应错误: {exc}")
        return 1

    with open(args.output, "w", encoding="utf-8") as file:
        file.write(report)
    print(f"研究报告已写入: {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
