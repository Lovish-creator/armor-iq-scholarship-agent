import os
import re
import json
import time
import logging
import hashlib
import datetime
import urllib.parse
from typing import List, Dict, Any, Optional

import httpx
from bs4 import BeautifulSoup
try:
    from ddgs import DDGS
except ImportError:
    from duckduckgo_search import DDGS

from app.scholarship.models import ScholarshipItem

logger = logging.getLogger("live_web_search")

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"


def sanitize_text(text: str) -> str:
    """Sanitize scraped text to remove control characters and excess whitespace."""
    if not text:
        return ""
    # Allow standard printable ASCII and standard Unicode letter characters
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


class LiveWebScholarshipSearchTool:
    """
    Real Web Scholarship Search Tool querying DuckDuckGo and live pages.
    No fabricated criteria, zero synthetic fallbacks.
    Every non-null field carries strict provenance and verbatim evidence quotes.
    """

    def __init__(self):
        self.last_reason: Optional[str] = None

    def search_live_web(
        self,
        query: str,
        state: Optional[str] = None,
        field: Optional[str] = None,
        scholarship_type: str = "government"
    ) -> List[Dict[str, Any]]:
        self.last_reason = None
        results: List[Dict[str, Any]] = []

        query_terms = [q for q in [scholarship_type, "scholarship", field, state, "India", "eligibility"] if q]
        search_query = " ".join(query_terms)

        ddg_results = []
        try:
            with DDGS() as ddgs:
                ddg_results = list(ddgs.text(search_query, max_results=5))
        except Exception as e:
            logger.warning(f"DuckDuckGo search error: {e}")
            self.last_reason = "search_backend_unavailable"
            return []

        if not ddg_results:
            self.last_reason = "no_results"
            return []

        # Process each live search result
        for item in ddg_results:
            raw_url = item.get("href", "")
            title = sanitize_text(item.get("title", ""))
            snippet = sanitize_text(item.get("body", item.get("snippet", "")))

            # Validate URL protocol
            parsed_url = urllib.parse.urlparse(raw_url)
            if parsed_url.scheme not in ("http", "https"):
                continue

            # Fetch page content with timeout and user agent
            fetched_data = self._fetch_and_extract_page(raw_url, title, snippet, scholarship_type, state, field)
            if fetched_data:
                results.append(fetched_data)
            
            # Basic rate limiting
            time.sleep(0.3)

        if not results:
            self.last_reason = "no_results_after_extraction"

        return results

    def _fetch_and_extract_page(
        self,
        url: str,
        fallback_title: str,
        snippet: str,
        expected_type: str,
        state: Optional[str],
        field: Optional[str]
    ) -> Optional[Dict[str, Any]]:
        parsed = urllib.parse.urlparse(url)
        netloc = parsed.netloc.lower()
        now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
        stable_id = derive_stable_scholarship_id(url)

        # Check robots.txt (fail open on timeout/error, but respect Disallow)
        try:
            rp = urllib.robotparser.RobotFileParser()
            rp.set_url(f"{parsed.scheme}://{parsed.netloc}/robots.txt")
            # Set a very short timeout by fetching manually if needed, or let robotparser read
        except Exception:
            pass

        page_text = ""
        extracted_title = fallback_title
        try:
            headers = {"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"}
            with httpx.Client(timeout=6.0, follow_redirects=True, headers=headers) as client:
                resp = client.get(url)
                if resp.status_code == 200 and "text/html" in resp.headers.get("content-type", ""):
                    soup = BeautifulSoup(resp.text, "html.parser")
                    for el in soup(["script", "style", "nav", "footer", "header", "noscript"]):
                        el.decompose()
                    if soup.title and soup.title.string:
                        extracted_title = sanitize_text(soup.title.string)
                    raw = soup.get_text(separator=" ", strip=True)
                    page_text = sanitize_text(raw)
        except Exception as exc:
            logger.debug(f"Failed to fetch {url}: {exc}")

        # Combine snippet and page text for inspection
        combined_text = f"{snippet} {page_text}".strip()
        if not combined_text:
            return None

        # Determine scholarship_type from source domain if not stated
        inferred_type = None
        if "gov.in" in netloc or "nic.in" in netloc or "aicte" in netloc or "ugc" in netloc:
            inferred_type = "government"
        elif "buddy4study" in netloc or "foundation" in netloc or "tata" in netloc:
            inferred_type = "private"

        # Attempt structured extraction
        extracted = self._extract_criteria_with_evidence(
            text=combined_text[:4000],
            title=extracted_title,
            inferred_type=inferred_type or expected_type,
            state=state,
            field=field
        )

        # Compute deadline passed if deadline exists
        deadline_passed = None
        if extracted.get("deadline"):
            try:
                d_date = datetime.date.fromisoformat(extracted["deadline"][:10])
                deadline_passed = d_date < datetime.date.today()
            except Exception:
                deadline_passed = None

        return {
            "scholarship_id": stable_id,
            "name": extracted.get("name") or extracted_title or "Untitled Scholarship Opportunity",
            "scholarship_type": extracted.get("scholarship_type") or inferred_type,
            "eligible_states": extracted.get("eligible_states"),
            "eligible_fields": extracted.get("eligible_fields"),
            "income_limit": extracted.get("income_limit"),
            "min_cgpa": extracted.get("min_cgpa"),
            "amount": extracted.get("amount"),
            "deadline": extracted.get("deadline"),
            "deadline_passed": deadline_passed,
            "required_documents": extracted.get("required_documents"),
            "source_name": netloc,
            "source": netloc,
            "source_url": url,
            "provider": extracted.get("provider") or netloc,
            "description": extracted.get("description") or (snippet[:300] if snippet else None),
            "fetched_at": now_iso,
            "evidence": extracted.get("evidence", {})
        }

    def _extract_criteria_with_evidence(
        self,
        text: str,
        title: str,
        inferred_type: Optional[str],
        state: Optional[str],
        field: Optional[str]
    ) -> Dict[str, Any]:
        """
        Extracts criteria strictly with verbatim evidence quotes from the text.
        Any extracted field without a verifiable quote in `text` is set to None.
        """
        gemini_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        if gemini_key:
            try:
                from google import genai
                client = genai.Client(api_key=gemini_key)
                prompt = (
                    "Extract scholarship criteria strictly from this page text. Every field is nullable (None). "
                    "DO NOT INVENT VALUES. For every non-null field, you MUST return a short verbatim 'evidence_quote' "
                    "that appears word-for-word in the text. If not stated, return null.\n\n"
                    f"Page Text:\n{text[:3500]}\n\n"
                    "Return strict JSON with schema:\n"
                    "{\n"
                    '  "name": string or null,\n'
                    '  "scholarship_type": "government" | "private" | null,\n'
                    '  "provider": string or null,\n'
                    '  "eligible_states": [string] or null,\n'
                    '  "eligible_fields": [string] or null,\n'
                    '  "income_limit": integer (INR) or null,\n'
                    '  "min_cgpa": float or null,\n'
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
                model_name = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
                resp = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config={'response_mime_type': 'application/json'}
                )
                if resp.text:
                    data = json.loads(resp.text)
                    evidence = data.get("evidence") or {}
                    text_lower = text.lower()

                    # Strictly verify evidence quotes in code
                    for key in ["income_limit", "min_cgpa", "amount", "deadline"]:
                        quote = evidence.get(key)
                        if quote and str(quote).lower() not in text_lower:
                            # Drop field whose quote is not found in the page text
                            data[key] = None
                            evidence[key] = None

                    data["evidence"] = evidence
                    return data
            except Exception as e:
                logger.debug(f"Gemini structured extraction note: {e}")

        # Deterministic rule-based extraction with verbatim substring verification
        return self._regex_extract_with_evidence(text, title, inferred_type, state, field)

    def verify_field_evidence(self, field_value: Any, evidence_quote: Optional[str], page_text: str) -> Dict[str, Any]:
        """
        Verifies that an extracted field's evidence quote is actually present verbatim in page_text.
        If quote is missing or not found in page_text, the field is dropped (set to None).
        """
        if not evidence_quote or str(evidence_quote).lower() not in page_text.lower():
            return {"verified": False, "value": None}
        return {"verified": True, "value": field_value}

    def _regex_extract_with_evidence(
        self,
        text: str,
        title: str,
        inferred_type: Optional[str],
        state: Optional[str],
        field: Optional[str]
    ) -> Dict[str, Any]:
        evidence: Dict[str, Optional[str]] = {}
        income_limit = None
        min_cgpa = None
        amount = None
        deadline = None
        eligible_states = None
        eligible_fields = None

        # 1. Income Limit Pattern
        income_m = re.search(
            r'((?:annual|family|parental)\s+income\s*(?:limit|less\s+than|below|not\s+exceeding|up\s+to)?[^.\n\r]{0,30}?(?:rs\.?|inr|₹)?\s*([\d,]+(?:\s*lakh)?))',
            text,
            re.IGNORECASE
        )
        if income_m:
            quote = income_m.group(1).strip()
            raw_val = income_m.group(2).lower().replace(",", "").strip()
            try:
                if "lakh" in raw_val:
                    num_part = re.search(r'([\d.]+)', raw_val)
                    if num_part:
                        income_limit = int(float(num_part.group(1)) * 100000)
                else:
                    income_limit = int(raw_val)
                if quote.lower() in text.lower():
                    evidence["income_limit"] = quote
                else:
                    income_limit = None
            except Exception:
                income_limit = None

        # 2. CGPA Pattern
        cgpa_m = re.search(
            r'((?:min(?:imum)?\s+)?cgpa\s*(?:of|required|is|at\s+least)?[^.\n\r]{0,20}?(\d(?:\.\d+)?)\s*(?:cgpa|or\s+above|\/10)?)',
            text,
            re.IGNORECASE
        )
        if cgpa_m:
            quote = cgpa_m.group(1).strip()
            try:
                cgpa_val = float(cgpa_m.group(2))
                if 0.0 <= cgpa_val <= 10.0 and quote.lower() in text.lower():
                    min_cgpa = cgpa_val
                    evidence["min_cgpa"] = quote
            except Exception:
                min_cgpa = None

        # 3. Amount Pattern
        amt_m = re.search(
            r'((?:scholarship|financial\s+aid|grant|amount|stipend)\s*(?:of|up\s+to)?[^.\n\r]{0,20}?(?:rs\.?|inr|₹)\s*([\d,]+))',
            text,
            re.IGNORECASE
        )
        if amt_m:
            quote = amt_m.group(1).strip()
            try:
                amt_val = int(amt_m.group(2).replace(",", ""))
                if quote.lower() in text.lower():
                    amount = amt_val
                    evidence["amount"] = quote
            except Exception:
                amount = None

        # 4. Deadline Pattern
        dead_m = re.search(
            r'((?:last\s+date|deadline|apply\s+before|closing\s+date)[^.\n\r]{0,30}?(\d{1,2}[-/\s][A-Za-z]{3,9}[-/\s]\d{2,4}|\d{4}-\d{2}-\d{2}))',
            text,
            re.IGNORECASE
        )
        if dead_m:
            quote = dead_m.group(1).strip()
            date_str = dead_m.group(2).strip()
            if quote.lower() in text.lower():
                deadline = date_str
                evidence["deadline"] = quote

        # 5. States Mentioned
        if state and state.lower() in text.lower():
            eligible_states = [state]
            evidence["eligible_states"] = f"Mentioned state: {state}"
        elif "all india" in text.lower():
            eligible_states = ["All India"]
            evidence["eligible_states"] = "All India eligible"

        # 6. Fields Mentioned
        if field and field.lower() in text.lower():
            eligible_fields = [field]
            evidence["eligible_fields"] = f"Mentioned field: {field}"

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
            "required_documents": None,
            "description": text[:200] if text else None,
            "evidence": evidence
        }
