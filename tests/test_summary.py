import threading
from types import SimpleNamespace

import pytest
from google import genai

from youtube_mcp import summary
from youtube_mcp.errors import YouTubeError
from youtube_mcp.models import Video

VIDEO = Video(id="a" * 11, title="T", channel="C", url="https://www.youtube.com/watch?v=aaaaaaaaaaa")
KEY = "secret-key-123"


@pytest.fixture
def gemini(monkeypatch):
    """A stand-in for Google's client. Records the request; set `answer` to a text or an error."""
    state = SimpleNamespace(answer="A summary.", request=None)

    def create(**request):
        state.request = request
        if isinstance(state.answer, Exception):
            raise state.answer
        return SimpleNamespace(output_text=state.answer)

    summary._jobs.clear()
    monkeypatch.setenv("GEMINI_API_KEY", KEY)
    monkeypatch.delenv("YOUTUBE_MCP_GEMINI_MODEL", raising=False)
    monkeypatch.setattr(genai, "Client", lambda **k: SimpleNamespace(interactions=SimpleNamespace(create=create)))
    return state


def prompt(state):
    return next(p["text"] for p in state.request["input"] if p["type"] == "text")


def test_gemini_gets_the_video_itself(gemini):
    assert summary.watch(VIDEO) == "A summary."
    assert {"type": "video", "uri": VIDEO.url} in gemini.request["input"]
    assert gemini.request["model"] == "gemini-helium"


def test_focus_and_language_reach_the_prompt(gemini):
    summary.watch(VIDEO, focus="the pricing slide", language="Turkish")
    assert "the pricing slide" in prompt(gemini) and "Turkish" in prompt(gemini)


def test_default_language_is_the_videos_own(gemini):
    summary.watch(VIDEO)
    assert "language spoken in the video" in prompt(gemini)


def test_model_can_be_changed(gemini, monkeypatch):
    monkeypatch.setenv("YOUTUBE_MCP_GEMINI_MODEL", "other")
    summary.watch(VIDEO)
    assert gemini.request["model"] == "other"


def test_missing_key_says_what_to_do(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(YouTubeError, match="GEMINI_API_KEY.*get_transcript"):
        summary.watch(VIDEO)


def test_errors_do_not_show_the_key(gemini):
    gemini.answer = RuntimeError(f"400 bad request for key={KEY}")
    with pytest.raises(YouTubeError) as e:
        summary.watch(VIDEO)
    assert KEY not in str(e.value) and "400" in str(e.value)


@pytest.mark.parametrize("answer", ["", None])
def test_empty_answer_is_an_error(gemini, answer):
    gemini.answer = answer
    with pytest.raises(YouTubeError, match="empty"):
        summary.watch(VIDEO)


def test_client_stays_open_during_the_request(gemini, monkeypatch):
    """The real client closes its connection when it is garbage collected."""

    class Client:
        def __init__(self, **kwargs):
            self.state = SimpleNamespace(open=True)

            def create(**request):
                assert connection.open, "client has been closed"
                return SimpleNamespace(output_text="ok")

            connection = self.state
            self.interactions = SimpleNamespace(create=create)

        def __del__(self):
            self.state.open = False

    summary._jobs.clear()
    monkeypatch.setattr(genai, "Client", Client)
    assert summary.watch(VIDEO) == "ok"


def test_google_is_asked_not_to_store_the_request(gemini):
    summary.watch(VIDEO)
    assert gemini.request["store"] is False


def test_slow_summary_is_picked_up_by_the_next_call(gemini, monkeypatch):
    done, requests = threading.Event(), []

    def create(**request):
        requests.append(request)
        done.wait(5)
        return SimpleNamespace(output_text="Late summary.")

    monkeypatch.setattr(genai, "Client", lambda **k: SimpleNamespace(interactions=SimpleNamespace(create=create)))
    monkeypatch.setattr(summary, "_WAIT", 0.05)
    with pytest.raises(YouTubeError, match="still watching.*same arguments"):
        summary.watch(VIDEO, language="Turkish")
    done.set()
    monkeypatch.setattr(summary, "_WAIT", 5)
    assert summary.watch(VIDEO, language="Turkish") == "Late summary."
    assert len(requests) == 1


def test_another_question_is_another_request(gemini):
    summary.watch(VIDEO)
    gemini.answer = "About pricing."
    assert summary.watch(VIDEO, focus="pricing") == "About pricing."


def test_a_failed_summary_can_be_asked_again(gemini):
    gemini.answer = RuntimeError("503 busy")
    with pytest.raises(YouTubeError, match="503"):
        summary.watch(VIDEO)
    gemini.answer = "A summary."
    assert summary.watch(VIDEO) == "A summary."
