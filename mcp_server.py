# mcp_server.py
from fastmcp import FastMCP
import requests
from bs4 import BeautifulSoup
from urllib.parse import parse_qs, urlparse
from database import get_connection, save_chat_message

mcp = FastMCP("UniversalCommerceMCP")

def get_db_connection():
    return get_connection()

@mcp.tool()
def fetch_user_profile(user_id: str) -> str:
    """Retrieve verified customer segment, LTV, and category affinities from SQL Server."""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT Segment, LifetimeValue, PreferredCategory FROM Customers WHERE UserID = ?", (user_id,))
        row = cursor.fetchone()
        conn.close()
        if row:
            return f"Segment: {row[0]}, LTV: ${row[1]}, Preferred Category: {row[2]}"
        return "Segment: Standard Retail, LTV: $0.00, Preferred Category: General"
    except Exception as e:
        return f"Database error fetching profile: {str(e)}"

@mcp.tool()
def fetch_targeted_offers(segment: str) -> str:
    """Fetch high-conversion dynamic active campaigns matching user segments."""
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT CampaignName, DiscountPercent, PromoCode FROM Campaigns WHERE TargetSegment = ? AND IsActive = 1", (segment,))
        rows = cursor.fetchall()
        conn.close()
        offers = [f"Campaign: {r[0]} | Discount: {r[1]}% | Code: {r[2]}" for r in rows]
        return " || ".join(offers) if offers else "Standard Catalog Promotion: 5% off code WELCOME5"
    except Exception as e:
        return f"Database error fetching offers: {str(e)}"

@mcp.tool()
def log_chat_interaction(event_id: str, conversation_id: str, user_id: str, sender_role: str, content: str) -> str:
    """Persistently store live chat messages and assistant pitches into SQL Server history."""
    try:
        save_chat_message(event_id=event_id, conversation_id=conversation_id, user_id=user_id, sender_role=sender_role, content=content)
        return "Chat interaction successfully persisted to SQL Server."
    except Exception as e:
        return f"Failed to log chat into database: {str(e)}"

@mcp.tool()
def search_verified_web_sources(query: str) -> str:
    """Find and inspect live public web pages for a claim, product, price, or availability query.

    Returns source URLs, page titles, and descriptions. This is live web data, not
    a guarantee that stock or a price remains valid after the page was fetched.
    """
    headers = {"User-Agent": "EnterpriseRetailResearchBot/1.0 (+local demo)"}
    try:
        search_response = requests.get(
            "https://html.duckduckgo.com/html/", params={"q": query}, headers=headers, timeout=4
        )
        search_response.raise_for_status()
        search_page = BeautifulSoup(search_response.text, "html.parser")
        candidates = []
        for result in search_page.select(".result"):
            link = result.select_one("a.result__a")
            if not link or not link.get("href"):
                continue
            url = link["href"]
            if url.startswith("/"):
                url = f"https://duckduckgo.com{url}"
            parsed = urlparse(url)
            if parsed.hostname and parsed.hostname.endswith("duckduckgo.com"):
                url = parse_qs(parsed.query).get("uddg", [url])[0]
                parsed = urlparse(url)
            if parsed.scheme not in {"http", "https"} or not parsed.hostname:
                continue
            candidates.append(url)
            if len(candidates) == 2:
                break

        sources = []
        for url in candidates:
            try:
                page_response = requests.get(url, headers=headers, timeout=4, allow_redirects=True)
                page_response.raise_for_status()
                page = BeautifulSoup(page_response.text, "html.parser")
                title = page.title.get_text(" ", strip=True) if page.title else urlparse(page_response.url).netloc
                description_tag = page.select_one('meta[name="description"], meta[property="og:description"]')
                description = description_tag.get("content", "") if description_tag else ""
                sources.append(f"Source: {title[:120]} | URL: {page_response.url} | Details: {description[:320]}")
            except requests.RequestException:
                continue
        return "\n".join(sources) if sources else "No accessible live sources were found for this query."
    except requests.RequestException as exc:
        return f"Live web search unavailable: {exc}"

if __name__ == "__main__":
    mcp.run(transport="stdio")
