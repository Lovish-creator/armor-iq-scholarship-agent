import os
import re
import io
import json
import time
import logging
import hashlib
import datetime
import urllib.parse
from typing import List, Dict, Any, Optional

import httpx
from bs4 import BeautifulSoup
from pypdf import PdfReader
try:
    from ddgs import DDGS
except ImportError:
    from duckduckgo_search import DDGS

from app.tools.gemini_helper import generate_with_gemini

logger = logging.getLogger("live_web_search")

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

BOT_CHALLENGE_MARKERS = (
    "checking your browser",
    "just a moment...",
    "enable javascript and cookies to continue",
    "attention required! | cloudflare",
    "verify you are human",
)

STOP_WORDS = {
    "find", "and", "apply", "for", "scholarships", "scholarship", "i", "am",
    "eligible", "please", "show", "me", "the", "that", "to", "in", "of", "only",
    "get", "with", "want", "my", "can",
}


def sanitize_text(text: str) -> str:
    """Sanitize scraped text to remove control characters and excess whitespace."""
    if not text:
        return ""
    clean = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', ' ', text)
    return " ".join(clean.split())


def derive_stable_scholarship_id(url: str) -> str:
    """
    Derives a stable, deterministic ID from the canonical source URL.
    E.g. SCH-A1B2C3D4E5
    """
    parsed = urllib.parse.urlparse(url)
    clean_url = f"{parsed.scheme.lower()}://{parsed.netloc.lower()}{parsed.path.rstrip('/')}"
    digest = hashlib.sha256(clean_url.encode("utf-8")).hexdigest()[:10].upper()
    return f"SCH-{digest}"


def _strip_html(raw_html: Optional[str]) -> str:
    if not raw_html:
        return ""
    soup = BeautifulSoup(str(raw_html), "html.parser")
    return sanitize_text(soup.get_text(separator=" ", strip=True))


def _normalize_date(raw_date: Optional[str]) -> Optional[str]:
    if not raw_date:
        return None
    s = str(raw_date).strip()
    m_iso = re.search(r'(\d{4}-\d{2}-\d{2})', s)
    if m_iso:
        try:
            datetime.date.fromisoformat(m_iso.group(1))
            return m_iso.group(1)
        except ValueError:
            pass
    for fmt in (
        "%d-%m-%Y", "%d/%m/%Y", "%d %B %Y", "%d %b %Y",
        "%B %d, %Y", "%b %d, %Y", "%B %d %Y", "%b %d %Y",
    ):
        clean_s = re.sub(r'(\d+)(st|nd|rd|th)\b', r'\1', s, flags=re.IGNORECASE)
        try:
            dt = datetime.datetime.strptime(clean_s.strip(), fmt).date()
            return dt.isoformat()
        except ValueError:
            continue
    return None


def _condense_ddg_query(
    query: str,
    state: Optional[str],
    field: Optional[str],
    scholarship_type: str,
) -> List[str]:
    """
    Builds concise 3-5 word DuckDuckGo queries because DDGS reliably serves
    short focused queries whereas verbose sentences frequently return no results.
    """
    queries: List[str] = []
    q_clean = sanitize_text(query or "").replace("site:", "")
    # Extract non-filler keywords if query is a full natural-language prompt
    tokens = [w for w in re.findall(r"[A-Za-z0-9.-]+", q_clean) if w.lower() not in STOP_WORDS]

    type_word = scholarship_type if scholarship_type and scholarship_type.lower() != "all" else ""

    if tokens and len(tokens) <= 6:
        # Respect explicit short user query
        base = " ".join(tokens[:4])
        if "scholarship" not in base.lower():
            base = f"{base} scholarship".strip()
        queries.append(base)
    elif tokens:
        # Long natural-language prompt: build crisp phrase using structured filters + top keywords
        top_kw = " ".join(tokens[:3])
        queries.append(f"{top_kw} scholarship".strip())

    # Complementary targeted queries by scholarship type
    if scholarship_type.lower() in ("private", "all"):
        b4s_q = " ".join(p for p in ["buddy4study", field, state, "scholarship"] if p)
        if b4s_q not in queries:
            queries.append(b4s_q)
    if scholarship_type.lower() in ("government", "all"):
        gov_parts = [p for p in [state or "India", field, "government scholarship"] if p]
        gov_q = " ".join(gov_parts)
        if gov_q not in queries:
            queries.append(gov_q)
        nsp_q = " ".join(p for p in ["National Scholarship Portal", field, "scheme"] if p)
        if nsp_q not in queries:
            queries.append(nsp_q)

    if not queries:
        fallback_q = " ".join(p for p in [type_word, field, state, "scholarship India"] if p)
        queries.append(fallback_q or "India scholarship eligibility")

    # Deduplicate preserving order cleanly
    deduped: List[str] = []
    seen = set()
    for q in queries:
        ql = q.lower()
        if ql not in seen:
            seen.add(ql)
            deduped.append(q)
    return deduped[:3]


def _extract_smart_text_windows(text: str, max_chars: int = 10000) -> str:
    """
    Captures page intro plus relevant windows around eligibility/benefits/documents/deadline
    so critical facts buried deep in a scholarship portal are never cut off.
    """
    if not text or len(text) <= max_chars:
        return text

    chunks: List[str] = [text[:2800]]
    used_ranges = [(0, 2800)]
    keywords = ("eligib", "income", "cgpa", "percent", "marks", "document", "benefit", "award", "amount", "deadline", "last date")

    text_lower = text.lower()
    for kw in keywords:
        idx = text_lower.find(kw, 2500)
        if idx != -1:
            start = max(2500, idx - 350)
            end = min(len(text), idx + 900)
            # Check overlap with previous ranges
            if any(not (end <= s or start >= e) for s, e in used_ranges):
                continue
            chunks.append(text[start:end])
            used_ranges.append((start, end))
            if sum(len(c) for c in chunks) >= max_chars:
                break

    return " ... ".join(chunks)[:max_chars]


class LiveWebScholarshipSearchTool:
    """
    Real Web Scholarship Search Tool querying DuckDuckGo and live pages.
    Extracts Next.js __NEXT_DATA__ (Buddy4Study), JSON-LD, PDF guidelines (pypdf),
    and portal HTML sections without synthetic data.
    Every non-null field carries strict provenance and verbatim evidence quotes.
    """

    def __init__(self):
        self.last_reason: Optional[str] = None

    def _build_cache_key(
        self,
        query: str,
        state: Optional[str],
        field: Optional[str],
        scholarship_type: str,
    ) -> str:
        return "|".join([
            (scholarship_type or "all").strip().lower(),
            (state or "").strip().lower(),
            (field or "").strip().lower(),
            sanitize_text(query or "").lower(),
        ])

    def _get_cached_results(self, cache_key: str, ttl_seconds: int) -> Optional[List[Dict[str, Any]]]:
        if ttl_seconds <= 0:
            return None
        try:
            from mock_portal.database import get_db_connection
            conn = get_db_connection()
            row = conn.execute(
                "SELECT results_json, cached_at FROM search_cache WHERE cache_key = ?",
                (cache_key,),
            ).fetchone()
            conn.close()
            if not row:
                return None
            cached_dt = datetime.datetime.fromisoformat(row["cached_at"])
            if cached_dt.tzinfo is None:
                cached_dt = cached_dt.replace(tzinfo=datetime.timezone.utc)
            age = (datetime.datetime.now(datetime.timezone.utc) - cached_dt).total_seconds()
            if age <= ttl_seconds:
                parsed = json.loads(row["results_json"])
                if isinstance(parsed, list) and parsed:
                    return parsed
        except Exception as exc:
            logger.debug("Search cache read note: %s", exc)
        return None

    def _save_cached_results(self, cache_key: str, results: List[Dict[str, Any]], ttl_seconds: int) -> None:
        if ttl_seconds <= 0 or not results:
            return
        try:
            from mock_portal.database import get_db_connection
            now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
            conn = get_db_connection()
            conn.execute(
                "INSERT OR REPLACE INTO search_cache (cache_key, results_json, cached_at) VALUES (?, ?, ?)",
                (cache_key, json.dumps(results), now_iso),
            )
            conn.commit()
            conn.close()
        except Exception as exc:
            logger.debug("Search cache write note: %s", exc)

    def search_live_web(
        self,
        query: str = "",
        state: Optional[str] = None,
        field: Optional[str] = None,
        scholarship_type: str = "government",
        force_refresh: bool = False,
    ) -> List[Dict[str, Any]]:
        self.last_reason = None
        ttl_seconds = int(os.getenv("LIVE_SEARCH_CACHE_TTL_SECONDS", "900"))
        cache_key = self._build_cache_key(query, state, field, scholarship_type)
        if not force_refresh:
            cached = self._get_cached_results(cache_key, ttl_seconds)
            if cached is not None:
                self.last_reason = "cache_hit"
                return cached

        results: List[Dict[str, Any]] = []
        seen_ids = set()
        seen_urls = set()

        search_queries = _condense_ddg_query(query, state, field, scholarship_type)
        ddg_results: List[Dict[str, Any]] = []

        for sq in search_queries:
            try:
                with DDGS() as ddgs:
                    batch = list(ddgs.text(sq, region="in-en", max_results=4))
                    for b in batch:
                        href = b.get("href", "")
                        if href and href not in seen_urls:
                            seen_urls.add(href)
                            ddg_results.append(b)
            except Exception as exc:
                logger.debug("DDGS query '%s' note: %s", sq, exc)
                continue
            if len(ddg_results) >= 4:
                break

        if not ddg_results:
            self.last_reason = "no_results"
            return []

        search_started = time.monotonic()
        for item in ddg_results[:4]:
            if results and (time.monotonic() - search_started) > 16.0:
                break
            raw_url = item.get("href", "")
            title = sanitize_text(item.get("title", ""))
            snippet = sanitize_text(item.get("body", item.get("snippet", "")))

            parsed_url = urllib.parse.urlparse(raw_url)
            if parsed_url.scheme not in ("http", "https"):
                continue

            allow_llm = (time.monotonic() - search_started) < 12.0
            extracted_list = self._fetch_and_extract_page_items(
                url=raw_url,
                fallback_title=title,
                snippet=snippet,
                expected_type=scholarship_type,
                state=state,
                field=field,
                allow_llm=allow_llm,
            )
            for fetched in extracted_list:
                sid = fetched.get("scholarship_id")
                if sid and sid not in seen_ids:
                    seen_ids.add(sid)
                    results.append(fetched)

            time.sleep(0.05)
            if len(results) >= 8:
                break

        if not results:
            self.last_reason = "no_results_after_extraction"
        else:
            self._save_cached_results(cache_key, results, ttl_seconds)

        return results

    def _fetch_and_extract_page(
        self,
        url: str,
        fallback_title: str,
        snippet: str,
        expected_type: str,
        state: Optional[str],
        field: Optional[str],
    ) -> Optional[Dict[str, Any]]:
        """Backwards-compatible single-item wrapper around _fetch_and_extract_page_items."""
        items = self._fetch_and_extract_page_items(
            url=url,
            fallback_title=fallback_title,
            snippet=snippet,
            expected_type=expected_type,
            state=state,
            field=field,
        )
        return items[0] if items else None

    def _fetch_and_extract_page_items(
        self,
        url: str,
        fallback_title: str,
        snippet: str,
        expected_type: str,
        state: Optional[str],
        field: Optional[str],
        allow_llm: bool = True,
    ) -> List[Dict[str, Any]]:
        parsed = urllib.parse.urlparse(url)
        netloc = parsed.netloc.lower()
        now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()

        page_text = ""
        extracted_title = fallback_title
        resp_html = ""
        is_blocked_wall = False

        try:
            headers = {"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml,application/pdf"}
            with httpx.Client(timeout=5.0, follow_redirects=True, headers=headers) as client:
                resp = client.get(url)
                if resp.status_code != 200:
                    logger.debug("Skipping non-200 URL %s (status=%s)", url, resp.status_code)
                    # Do not invent or pollute DB from 403/404/Cloudflare block pages
                    return []

                ctype = resp.headers.get("content-type", "").lower()
                if "application/pdf" in ctype or url.lower().endswith(".pdf"):
                    if len(resp.content) <= 3 * 1024 * 1024:
                        try:
                            reader = PdfReader(io.BytesIO(resp.content))
                            pdf_txt = " ".join((p.extract_text() or "") for p in reader.pages[:8])
                            page_text = sanitize_text(pdf_txt)
                        except Exception as pdf_exc:
                            logger.debug("PDF parse note for %s: %s", url, pdf_exc)
                elif "text/html" in ctype or "application/xhtml" in ctype:
                    resp_html = resp.text
                    lower_html = resp_html[:3000].lower()
                    if any(marker in lower_html for marker in BOT_CHALLENGE_MARKERS) and len(resp_html) < 25000:
                        is_blocked_wall = True
        except Exception as exc:
            logger.debug("Failed to fetch %s: %s", url, exc)
            return []

        if is_blocked_wall:
            logger.debug("Skipping anti-bot challenge page: %s", url)
            return []

        # 1. Structured Next.js __NEXT_DATA__ extractor (Buddy4Study real live JSON)
        if resp_html:
            soup = BeautifulSoup(resp_html, "html.parser")
            next_script = soup.find("script", id="__NEXT_DATA__")
            if next_script and next_script.string and "buddy4study" in netloc:
                b4s_items = self._extract_from_buddy4study_next_data(
                    raw_json=next_script.string,
                    source_url=url,
                    now_iso=now_iso,
                    state=state,
                    field=field,
                    allow_llm=allow_llm,
                )
                if b4s_items:
                    return b4s_items

            # 2. Extract main/article content before dropping remaining boilerplate
            for el in soup(["script", "style", "nav", "footer", "header", "noscript"]):
                el.decompose()
            if soup.title and soup.title.string:
                extracted_title = sanitize_text(soup.title.string)

            main_el = soup.find("main") or soup.find("article")
            if main_el:
                main_raw = sanitize_text(main_el.get_text(separator=" ", strip=True))
                if len(main_raw) >= 250:
                    page_text = main_raw
            if not page_text:
                page_text = sanitize_text(soup.get_text(separator=" ", strip=True))

        combined_text = f"{snippet} {page_text}".strip()
        if not combined_text or len(combined_text) < 40:
            return []

        # Filter obvious generic bot errors or empty titles
        if any(marker in combined_text[:400].lower() for marker in BOT_CHALLENGE_MARKERS):
            return []

        inferred_type = self._infer_scholarship_type(netloc, combined_text, extracted_title)
        text_for_extraction = _extract_smart_text_windows(combined_text, max_chars=10000)

        extracted = self._extract_criteria_with_evidence(
            text=text_for_extraction,
            title=extracted_title,
            inferred_type=inferred_type or expected_type,
            state=state,
            field=field,
            allow_llm=allow_llm,
        )

        norm_deadline = _normalize_date(extracted.get("deadline"))
        deadline_passed = None
        if norm_deadline:
            try:
                deadline_passed = datetime.date.fromisoformat(norm_deadline) < datetime.date.today()
            except Exception:
                deadline_passed = None

        return [{
            "scholarship_id": derive_stable_scholarship_id(url),
            "name": extracted.get("name") or extracted_title or "Untitled Scholarship Opportunity",
            "scholarship_type": extracted.get("scholarship_type") or inferred_type,
            "eligible_states": extracted.get("eligible_states"),
            "eligible_fields": extracted.get("eligible_fields"),
            "income_limit": extracted.get("income_limit"),
            "min_cgpa": extracted.get("min_cgpa"),
            "amount": extracted.get("amount"),
            "deadline": norm_deadline or extracted.get("deadline"),
            "deadline_passed": deadline_passed,
            "required_documents": extracted.get("required_documents"),
            "source_name": netloc,
            "source": netloc,
            "source_url": url,
            "apply_url": url,
            "provider": extracted.get("provider") or netloc,
            "description": extracted.get("description") or (snippet[:300] if snippet else text_for_extraction[:250]),
            "fetched_at": now_iso,
            "evidence": extracted.get("evidence", {}),
            "criteria_flags": extracted.get("criteria_flags") or {},
        }]

    def _infer_scholarship_type(
        self, netloc: str, text: str, title: str
    ) -> Optional[str]:
        if any(k in netloc for k in ("gov.in", "nic.in", "aicte", "ugc", "nsp")):
            return "government"
        combined_title = f"{title} {text[:400]}".lower()
        if any(k in combined_title for k in (
            "post matric", "post-matric", "aicte pragati", "aicte saksham",
            "central sector scheme", "government of ", "state government", "ministry of"
        )):
            return "government"
        if any(k in netloc for k in ("buddy4study", "tata", "kotak", "reliance", "hdfc", "foundation")):
            return "private"
        return None

    def _extract_from_buddy4study_next_data(
        self,
        raw_json: str,
        source_url: str,
        now_iso: str,
        state: Optional[str],
        field: Optional[str],
        allow_llm: bool = True,
    ) -> List[Dict[str, Any]]:
        """
        Extracts genuine open scholarships directly from Buddy4Study Next.js
        __NEXT_DATA__ JSON payload with verbatim text evidence and real URLs.
        """
        try:
            nd = json.loads(raw_json)
        except Exception:
            return []

        props_sch = (nd.get("props") or {}).get("pageProps") or {}
        sch_wrapper = props_sch.get("scholarship") or {}
        if not isinstance(sch_wrapper, dict):
            return []

        brand_page = sch_wrapper.get("brandPage") or {}
        raw_programs = []
        if isinstance(brand_page.get("scholarships"), list):
            raw_programs.extend(brand_page["scholarships"])
        elif isinstance(sch_wrapper.get("scholarship"), dict):
            raw_programs.append(sch_wrapper["scholarship"])

        if not raw_programs:
            return []

        today = datetime.date.today()
        provider_name = sanitize_text(brand_page.get("name") or "") or "Buddy4Study"

        # Prefer active/upcoming scholarships (deadline >= today or deadlineDateDiff >= 0)
        scored_programs = []
        for prog in raw_programs:
            if not isinstance(prog, dict):
                continue
            raw_title = prog.get("title") or prog.get("scholarshipName")
            if not raw_title:
                continue
            prog = {**prog, "title": raw_title}
            dl = _normalize_date(prog.get("deadline"))
            is_open = True
            if dl:
                try:
                    is_open = datetime.date.fromisoformat(dl) >= today
                except Exception:
                    pass
            elif isinstance(prog.get("deadlineDateDiff"), (int, float)):
                is_open = prog["deadlineDateDiff"] >= 0

            # Skip very old expired editions when open programs exist
            diff_val = prog.get("deadlineDateDiff")
            if isinstance(diff_val, (int, float)) and diff_val < -90:
                continue

            match_score = 0
            title_elig = f"{prog.get('title', '')} {prog.get('eligibility', '')}".lower()
            if field and field.lower() in title_elig:
                match_score += 2
            if is_open:
                match_score += 5
            scored_programs.append((match_score, is_open, dl, prog))

        if not scored_programs:
            return []

        scored_programs.sort(key=lambda x: x[0], reverse=True)
        extracted_items: List[Dict[str, Any]] = []

        for _, is_open, norm_dl, prog in scored_programs[:3]:
            title = sanitize_text(prog.get("title", ""))
            elig_txt = _strip_html(prog.get("eligibility"))
            ben_txt = _strip_html(prog.get("benefits") or prog.get("purposeAward") or prog.get("benefitDetail"))
            doc_raw = prog.get("requiredDocument") or ""
            doc_txt = ", ".join(str(x) for x in doc_raw) if isinstance(doc_raw, list) else _strip_html(doc_raw)
            offered_txt = _strip_html(prog.get("offeredBy"))
            if offered_txt.lower() in ("n/a", "na", "-"):
                offered_txt = ""

            combined_section_text = sanitize_text(
                f"{title}. Eligibility: {elig_txt}. Benefits: {ben_txt}. "
                f"Required Documents: {doc_txt}. Deadline: {norm_dl or prog.get('deadline') or ''}"
            )

            # Parse required document bullet list verbatim from Buddy4Study HTML or list
            req_docs_list: Optional[List[str]] = None
            if isinstance(doc_raw, list):
                li_items = [sanitize_text(str(d)) for d in doc_raw if d and len(str(d).strip()) > 2]
                if li_items:
                    req_docs_list = li_items
            elif doc_raw:
                doc_soup = BeautifulSoup(doc_raw, "html.parser")
                li_items = [sanitize_text(li.get_text(" ", strip=True)) for li in doc_soup.find_all("li")]
                li_items = [d for d in li_items if d and len(d) > 2]
                if li_items:
                    req_docs_list = li_items

            # Run structured extraction grounded verbatim in this program's text
            inferred_type = self._infer_scholarship_type("buddy4study.com", combined_section_text, title) or "private"
            criteria = self._regex_extract_with_evidence(
                text=combined_section_text,
                title=title,
                inferred_type=inferred_type,
                state=state,
                field=field,
            )

            # Use Gemini only when structured regex missed both income_limit and amount
            if allow_llm and criteria.get("income_limit") is None and criteria.get("amount") is None and (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")):
                gem_criteria = self._extract_criteria_with_evidence(
                    text=combined_section_text,
                    title=title,
                    inferred_type=inferred_type,
                    state=state,
                    field=field,
                    allow_llm=True,
                )
                # Merge non-null verified fields cleanly
                for k in ("income_limit", "min_cgpa", "amount", "eligible_states", "eligible_fields", "description"):
                    if gem_criteria.get(k) is not None and not criteria.get(k):
                        criteria[k] = gem_criteria[k]
                        if (gem_criteria.get("evidence") or {}).get(k):
                            criteria.setdefault("evidence", {})[k] = gem_criteria["evidence"][k]

            slug = prog.get("slug") or ""
            page_slug = prog.get("pageSlug") or ""
            if page_slug:
                canon_url = f"https://www.buddy4study.com/{page_slug.lstrip('/')}#{slug or prog.get('scholarshipId', '')}"
            else:
                canon_url = f"{source_url.rstrip('/')}#{slug or prog.get('scholarshipId', '')}"

            bsid = prog.get("bsid") or str(prog.get("scholarshipId") or "")
            sid = f"B4S-{bsid.upper()}" if bsid else derive_stable_scholarship_id(canon_url)

            evidence = criteria.get("evidence") or {}
            if norm_dl and not evidence.get("deadline"):
                evidence["deadline"] = f"Deadline: {norm_dl}"

            extracted_items.append({
                "scholarship_id": sid,
                "name": title,
                "scholarship_type": criteria.get("scholarship_type") or inferred_type,
                "eligible_states": criteria.get("eligible_states"),
                "eligible_fields": criteria.get("eligible_fields"),
                "income_limit": criteria.get("income_limit"),
                "min_cgpa": criteria.get("min_cgpa"),
                "amount": criteria.get("amount"),
                "deadline": norm_dl,
                "deadline_passed": (not is_open) if norm_dl else None,
                "required_documents": req_docs_list or criteria.get("required_documents"),
                "source_name": "Buddy4Study",
                "source": "Buddy4Study",
                "source_url": source_url,
                "apply_url": prog.get("applyLink") or source_url,
                "provider": offered_txt or provider_name,
                "description": sanitize_text(ben_txt or elig_txt)[:280] or criteria.get("description"),
                "fetched_at": now_iso,
                "evidence": evidence,
                "criteria_flags": criteria.get("criteria_flags") or {},
            })

        return extracted_items

    def _extract_criteria_with_evidence(
        self,
        text: str,
        title: str,
        inferred_type: Optional[str],
        state: Optional[str],
        field: Optional[str],
        allow_llm: bool = True,
    ) -> Dict[str, Any]:
        """
        Extracts criteria strictly with verbatim evidence quotes from the text.
        Any extracted field without a verifiable quote in `text` is dropped (set to None).
        """
        if not allow_llm or not (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")):
            return self._regex_extract_with_evidence(text, title, inferred_type, state, field)
        prompt = (
            "Extract scholarship criteria strictly from this source text. Every field is nullable (null). "
            "DO NOT INVENT VALUES. If a percentage marks cutoff is stated (e.g. 'minimum of 60% marks'), convert to 10-point min_cgpa (e.g. 6.0) ONLY and put the exact quote in evidence.min_cgpa. "
            "For every non-null criterion, you MUST return an exact verbatim 'evidence' substring that appears word-for-word in the text. If not stated, return null.\n\n"
            f"Title: {title}\n"
            f"Source Text:\n{text[:8000]}\n\n"
            "Return strict JSON matching schema:\n"
            "{\n"
            '  "name": string or null,\n'
            '  "scholarship_type": "government" | "private" | null,\n'
            '  "provider": string or null,\n'
            '  "eligible_states": [string] or null,\n'
            '  "eligible_fields": [string] or null,\n'
            '  "income_limit": integer (INR) or null,\n'
            '  "min_cgpa": float (0-10) or null,\n'
            '  "amount": integer (INR) or null,\n'
            '  "deadline": string (YYYY-MM-DD) or null,\n'
            '  "required_documents": [string] or null,\n'
            '  "description": string or null,\n'
            '  "evidence": {\n'
            '    "income_limit": string or null,\n'
            '    "min_cgpa": string or null,\n'
            '    "amount": string or null,\n'
            '    "deadline": string or null,\n'
            '    "eligible_states": string or null,\n'
            '    "eligible_fields": string or null\n'
            "  }\n"
            "}"
        )

        resp_text, _ = generate_with_gemini(prompt, response_mime_type="application/json")
        if resp_text:
            try:
                data = json.loads(resp_text)
                evidence = data.get("evidence") or {}
                text_lower = text.lower()

                # Strictly verify verbatim evidence quotes against source text
                for key in ["income_limit", "min_cgpa", "amount", "deadline", "eligible_states", "eligible_fields"]:
                    val = data.get(key)
                    if val is None:
                        continue
                    quote = evidence.get(key)
                    if not quote or str(quote).lower() not in text_lower:
                        data[key] = None
                        evidence[key] = None

                data["evidence"] = evidence
                # Fill in any remaining missed fields safely via regex grounded on the same text
                regex_data = self._regex_extract_with_evidence(text, title, inferred_type, state, field)
                for key in ["income_limit", "min_cgpa", "amount", "deadline", "eligible_states", "eligible_fields", "required_documents"]:
                    if data.get(key) is None and regex_data.get(key) is not None:
                        data[key] = regex_data[key]
                        if (regex_data.get("evidence") or {}).get(key):
                            data["evidence"][key] = regex_data["evidence"][key]
                data["criteria_flags"] = regex_data.get("criteria_flags") or {}
                return data
            except Exception as exc:
                logger.debug("Gemini JSON parse note: %s", exc)

        return self._regex_extract_with_evidence(text, title, inferred_type, state, field)

    def verify_field_evidence(
        self, field_value: Any, evidence_quote: Optional[str], page_text: str
    ) -> Dict[str, Any]:
        """
        Verifies that an extracted field's evidence quote is actually present verbatim in page_text.
        If quote is missing or not found in page_text, the field is dropped (set to None).
        """
        if not evidence_quote or str(evidence_quote).lower() not in page_text.lower():
            return {"verified": False, "value": None}
        return {"verified": True, "value": field_value}

    def _find_verbatim_window(self, text: str, term: str, radius: int = 45) -> Optional[str]:
        idx = text.lower().find(term.lower())
        if idx == -1:
            return None
        start = max(0, idx - radius)
        end = min(len(text), idx + len(term) + radius)
        return text[start:end].strip()

    def _regex_extract_with_evidence(
        self,
        text: str,
        title: str,
        inferred_type: Optional[str],
        state: Optional[str],
        field: Optional[str],
    ) -> Dict[str, Any]:
        evidence: Dict[str, Optional[str]] = {}
        income_limit = None
        min_cgpa = None
        amount = None
        deadline = None
        eligible_states = None
        eligible_fields = None
        required_documents: Optional[List[str]] = None

        text_lower = text.lower()

        # 1. Income Limit Pattern (handles numeric INR & X lakh)
        income_m = re.search(
            r'((?:annual|family|parental)[^.\n\r]{0,35}?\bincome\b[^.\n\r]{0,35}?(?:rs\.?|inr|₹)?\s*([\d,]+(?:\.\d+)?)\s*(lakh|lakhs|cr)?)',
            text,
            re.IGNORECASE,
        )
        if not income_m:
            income_m = re.search(
                r'(income\s*(?:limit|ceiling|less\s+than|below|not\s+exceed|up\s+to)[^.\n\r]{0,30}?(?:rs\.?|inr|₹)?\s*([\d,]+(?:\.\d+)?)\s*(lakh|lakhs)?)',
                text,
                re.IGNORECASE,
            )
        if income_m:
            quote = income_m.group(1).strip()
            raw_num = income_m.group(2).replace(",", "").strip()
            unit = (income_m.group(3) or "").lower()
            try:
                val_f = float(raw_num)
                if "lakh" in unit:
                    val_i = int(val_f * 100000)
                elif "cr" in unit:
                    val_i = int(val_f * 10000000)
                else:
                    val_i = int(val_f)
                if val_i >= 10000 and quote.lower() in text_lower:
                    income_limit = val_i
                    evidence["income_limit"] = quote
            except Exception:
                income_limit = None

        criteria_flags: Dict[str, str] = {}
        if income_limit is None:
            no_inc_m = re.search(
                r'((?:no|without\s+any|regardless\s+of|irrespective\s+of)\s+(?:family\s+|annual\s+)?income\s+(?:limit|ceiling|criteria|restriction|bar|cap)|no\s+income\s+(?:limit|cap))',
                text,
                re.IGNORECASE,
            )
            if no_inc_m:
                quote = no_inc_m.group(1).strip()
                if quote.lower() in text_lower:
                    criteria_flags["income_limit"] = "not_required"
                    evidence["income_limit"] = quote

        # 2. CGPA or Percentage Marks Pattern
        cgpa_m = re.search(
            r'((?:min(?:imum)?\s+)?cgpa\s*(?:of|required|is|at\s+least)?[^.\n\r]{0,20}?(\d(?:\.\d+)?)\s*(?:cgpa|or\s+above|\/10)?)',
            text,
            re.IGNORECASE,
        )
        if cgpa_m:
            quote = cgpa_m.group(1).strip()
            try:
                cgpa_val = float(cgpa_m.group(2))
                if 0.0 <= cgpa_val <= 10.0 and quote.lower() in text_lower:
                    min_cgpa = cgpa_val
                    evidence["min_cgpa"] = quote
            except Exception:
                min_cgpa = None
        else:
            pct_m = re.search(
                r'((?:minimum|at\s+least|secured|aggregate)[^.\n\r]{0,30}?(\d{2}(?:\.\d+)?)\s*%\s*(?:marks|aggregate|or\s+more|or\s+above|in\s+class)?)',
                text,
                re.IGNORECASE,
            )
            if pct_m:
                quote = pct_m.group(1).strip()
                try:
                    pct_val = float(pct_m.group(2))
                    if 30.0 <= pct_val <= 100.0 and quote.lower() in text_lower:
                        min_cgpa = round(pct_val / 10.0, 2)
                        evidence["min_cgpa"] = quote
                except Exception:
                    min_cgpa = None

        if min_cgpa is None:
            no_cgpa_m = re.search(
                r'((?:no|without\s+any|regardless\s+of)\s+(?:minimum\s+)?(?:marks|percentage|cgpa|gpa)\s+(?:limit|criteria|requirement|cutoff)|no\s+minimum\s+(?:marks|cgpa|percentage))',
                text,
                re.IGNORECASE,
            )
            if no_cgpa_m:
                quote = no_cgpa_m.group(1).strip()
                if quote.lower() in text_lower:
                    criteria_flags["min_cgpa"] = "not_required"
                    evidence["min_cgpa"] = quote

        # 3. Award Amount Pattern
        amt_m = re.search(
            r'((?:scholarship|financial\s+aid|grant|award|amount|stipend|receive|benefits?|assistance)[^.\n\r]{0,35}?(?:rs\.?|inr|₹)\s*([\d,]+(?:\.\d+)?)\s*(lakh|lakhs)?)',
            text,
            re.IGNORECASE,
        )
        if amt_m:
            quote = amt_m.group(1).strip()
            raw_num = amt_m.group(2).replace(",", "").strip()
            unit = (amt_m.group(3) or "").lower()
            try:
                val_f = float(raw_num)
                amt_val = int(val_f * 100000) if "lakh" in unit else int(val_f)
                if amt_val > 0 and quote.lower() in text_lower:
                    amount = amt_val
                    evidence["amount"] = quote
            except Exception:
                amount = None

        # 4. Deadline Pattern (non-greedy prefix + word boundary so 31-12-2026 never truncates to 1-12-2026)
        dead_m = re.search(
            r'((?:last\s+date|deadline|apply\s+before|closing\s+date)[^.\n\r:]{0,25}?:?\s*\b(\d{4}-\d{2}-\d{2}|\d{1,2}[-/\s][A-Za-z]{3,9}[-/\s]\d{2,4}|\d{1,2}[/-]\d{1,2}[/-]\d{4})\b)',
            text,
            re.IGNORECASE,
        )
        if dead_m:
            quote = dead_m.group(1).strip()
            norm_d = _normalize_date(dead_m.group(2).strip())
            if norm_d and quote.lower() in text_lower:
                deadline = norm_d
                evidence["deadline"] = quote

        # 5. States / National Eligibility Mentioned (verbatim window!)
        if state:
            win = self._find_verbatim_window(text, state)
            if win:
                eligible_states = [state]
                evidence["eligible_states"] = win

        if not eligible_states:
            for nat_phrase in ("all india", "pan india", "across india", "any state in india", "indian students", "indian nationals", "domicile of india", "citizen of india"):
                win = self._find_verbatim_window(text, nat_phrase)
                if win:
                    eligible_states = ["All India"]
                    evidence["eligible_states"] = win
                    break

        # 6. Academic Fields Mentioned (verbatim window!)
        field_candidates = [field] if field else []
        for extra_f in ("Engineering", "B.Tech", "B.E.", "Computer Science", "Technology", "Diploma", "Undergraduate", "Graduation", "Medicine"):
            if extra_f not in field_candidates:
                field_candidates.append(extra_f)

        found_fields = []
        first_field_win = None
        for fc in field_candidates:
            if not fc:
                continue
            win = self._find_verbatim_window(text, fc)
            if win:
                found_fields.append(fc)
                if not first_field_win:
                    first_field_win = win
        if found_fields and first_field_win:
            eligible_fields = found_fields[:4]
            evidence["eligible_fields"] = first_field_win

        # 7. Required Documents Extraction (strictly verbatim keywords present)
        doc_patterns = [
            ("income_certificate.pdf", r'income\s+certificate'),
            ("marksheet_12th.pdf", r'(?:class\s*12|12th|previous\s+year)\s+marksheet'),
            ("domicile_proof.pdf", r'domicile\s+(?:certificate|proof)'),
            ("admission_letter.pdf", r'(?:admission\s+letter|bonafide\s+certificate|fee\s+receipt)'),
            ("aadhaar_card.pdf", r'aadhaar'),
            ("bank_passbook.pdf", r'bank\s+(?:passbook|account\s+details)'),
        ]
        found_docs = []
        for canonical_doc, pat in doc_patterns:
            if re.search(pat, text, re.IGNORECASE):
                found_docs.append(canonical_doc)
        if found_docs:
            required_documents = found_docs

        return {
            "name": title,
            "scholarship_type": inferred_type,
            "provider": None,
            "eligible_states": eligible_states,
            "eligible_fields": eligible_fields,
            "income_limit": income_limit,
            "min_cgpa": min_cgpa,
            "amount": amount,
            "deadline": deadline,
            "required_documents": required_documents,
            "description": text[:240] if text else None,
            "evidence": evidence,
            "criteria_flags": criteria_flags,
        }
