"""YouTube Data API search for dashboard video recommendations."""

import asyncio
from typing import Any

import httpx
from fastapi import APIRouter
from loguru import logger
from pydantic import BaseModel, Field

from nova_study.database.connection import get_active_user_id
from nova_study.exceptions import ConfigurationError, ExternalServiceError, InvalidInputError
from nova_study.utils.encryption import get_secret_from_env

router = APIRouter(tags=["youtube"])

YOUTUBE_SEARCH_URL = "https://www.googleapis.com/youtube/v3/search"
MAX_QUERIES = 4
MAX_VIDEOS_PER_QUERY = 3
MAX_QUERY_LENGTH = 200


class YouTubeSearchRequest(BaseModel):
    queries: list[str] = Field(min_length=1, max_length=MAX_QUERIES)


async def _search_videos(
    client: httpx.AsyncClient,
    query: str,
    api_key: str,
) -> list[dict[str, str]]:
    try:
        response = await client.get(
            YOUTUBE_SEARCH_URL,
            params={
                "key": api_key,
                "part": "snippet",
                "q": query,
                "type": "video",
                "videoEmbeddable": "true",
                "maxResults": MAX_VIDEOS_PER_QUERY,
                "order": "relevance",
            },
        )
        response.raise_for_status()
    except httpx.TimeoutException as exc:
        raise ExternalServiceError("YouTube video search timed out. Please try again.") from exc
    except httpx.HTTPStatusError as exc:
        status_code = exc.response.status_code
        logger.warning("YouTube Data API request failed with status {}", status_code)
        if status_code == 403:
            raise ExternalServiceError(
                "YouTube Data API rejected the request. Check that YouTube Data API v3 is "
                "enabled for YOUTUBE_API_KEY and that quota is available."
            ) from exc
        raise ExternalServiceError("YouTube video search is unavailable. Please try again.") from exc
    except httpx.RequestError as exc:
        raise ExternalServiceError("Could not reach YouTube video search.") from exc

    try:
        payload: Any = response.json()
    except ValueError as exc:
        raise ExternalServiceError("YouTube returned an invalid search response.") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
        raise ExternalServiceError("YouTube returned an invalid search response.")

    videos = []
    for item in payload["items"]:
        if not isinstance(item, dict):
            continue
        video_id = item.get("id")
        snippet = item.get("snippet")
        if not isinstance(video_id, dict) or not isinstance(snippet, dict):
            continue
        identifier = video_id.get("videoId")
        if not isinstance(identifier, str) or not identifier:
            continue
        thumbnails = snippet.get("thumbnails")
        thumbnail_url = ""
        if isinstance(thumbnails, dict):
            for size in ("high", "medium", "default"):
                thumbnail = thumbnails.get(size)
                if isinstance(thumbnail, dict) and isinstance(thumbnail.get("url"), str):
                    thumbnail_url = thumbnail["url"]
                    break
        videos.append(
            {
                "video_id": identifier,
                "title": str(snippet.get("title") or "YouTube video"),
                "description": str(snippet.get("description") or ""),
                "thumbnail_url": thumbnail_url,
                "channel_title": str(snippet.get("channelTitle") or ""),
                "published_at": str(snippet.get("publishedAt") or ""),
            }
        )
    return videos


@router.post("/youtube/search")
async def search_youtube_videos(payload: YouTubeSearchRequest) -> dict[str, list[dict[str, Any]]]:
    get_active_user_id()
    api_key = get_secret_from_env("YOUTUBE_API_KEY")
    if not api_key:
        raise ConfigurationError(
            "YouTube video recommendations are not configured. Set YOUTUBE_API_KEY on the backend."
        )

    queries = []
    seen = set()
    for raw_query in payload.queries:
        query = raw_query.strip()
        if not query or len(query) > MAX_QUERY_LENGTH:
            raise InvalidInputError(
                f"YouTube search queries must contain 1 to {MAX_QUERY_LENGTH} characters."
            )
        if query.casefold() not in seen:
            seen.add(query.casefold())
            queries.append(query)

    if not queries:
        raise InvalidInputError("At least one YouTube search query is required.")

    async with httpx.AsyncClient(timeout=10) as client:
        videos = await asyncio.gather(
            *(_search_videos(client, query, api_key) for query in queries)
        )

    return {
        "results": [
            {"query": query, "videos": query_videos}
            for query, query_videos in zip(queries, videos, strict=True)
        ]
    }
