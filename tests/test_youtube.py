import httpx
import pytest

from api.routers import youtube
from nova_study.exceptions import ConfigurationError


@pytest.mark.asyncio
async def test_search_youtube_videos_returns_embeddable_video_metadata(monkeypatch):
    monkeypatch.setattr(youtube, "get_secret_from_env", lambda name: "test-youtube-key")

    async def handle_request(request: httpx.Request) -> httpx.Response:
        assert request.url.params["key"] == "test-youtube-key"
        assert request.url.params["q"] == "Calculus limits tutorial"
        assert request.url.params["videoEmbeddable"] == "true"
        assert request.url.params["maxResults"] == "3"
        return httpx.Response(
            200,
            json={
                "items": [
                    {
                        "id": {"videoId": "video-123"},
                        "snippet": {
                            "title": "Understanding limits",
                            "description": "A calculus lesson",
                            "channelTitle": "Study Channel",
                            "publishedAt": "2026-01-01T00:00:00Z",
                            "thumbnails": {"high": {"url": "https://img.example/video.jpg"}},
                        },
                    },
                    {
                        "id": {"videoId": "video-456"},
                        "snippet": {
                            "title": "Limits worked examples",
                            "description": "More practice with limits",
                            "channelTitle": "Math Lessons",
                            "publishedAt": "2026-02-01T00:00:00Z",
                            "thumbnails": {"medium": {"url": "https://img.example/video-2.jpg"}},
                        },
                    },
                ]
            },
        )

    client = httpx.AsyncClient(transport=httpx.MockTransport(handle_request))
    monkeypatch.setattr(youtube.httpx, "AsyncClient", lambda timeout: client)

    response = await youtube.search_youtube_videos(
        youtube.YouTubeSearchRequest(queries=["Calculus limits tutorial"])
    )

    assert response["results"] == [
        {
            "query": "Calculus limits tutorial",
            "videos": [
                {
                    "video_id": "video-123",
                    "title": "Understanding limits",
                    "description": "A calculus lesson",
                    "thumbnail_url": "https://img.example/video.jpg",
                    "channel_title": "Study Channel",
                    "published_at": "2026-01-01T00:00:00Z",
                },
                {
                    "video_id": "video-456",
                    "title": "Limits worked examples",
                    "description": "More practice with limits",
                    "thumbnail_url": "https://img.example/video-2.jpg",
                    "channel_title": "Math Lessons",
                    "published_at": "2026-02-01T00:00:00Z",
                },
            ],
        }
    ]


@pytest.mark.asyncio
async def test_search_youtube_videos_requires_backend_api_key(monkeypatch):
    monkeypatch.setattr(youtube, "get_secret_from_env", lambda name: None)

    with pytest.raises(ConfigurationError, match="YOUTUBE_API_KEY"):
        await youtube.search_youtube_videos(
            youtube.YouTubeSearchRequest(queries=["Calculus limits tutorial"])
        )
