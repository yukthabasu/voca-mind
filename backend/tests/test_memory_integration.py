import json
import pytest

from app.ai.ollama_generator import OllamaResponseGenerator

from app.schemas.orchestrator import (
    OrchestrationRequest,
    PrivateMemoryContext,
)

from app.services.conversation_orchestrator import (
    ConversationOrchestrator,
    DeterministicFakeResponseGenerator,
)


MEMORY = PrivateMemoryContext(
    category="ongoing_concern",
    content="Synthetic college assignment concern",
)


class RecordingOllama(OllamaResponseGenerator):

    def __init__(self):
        super().__init__()
        self.calls = []

    async def generate_response(
        self,
        message,
        retrieved_chunks=None,
        context=None,
    ):
        self.calls.append(context)

        return (
            "That sounds difficult. "
            "You can share what is on your mind."
        )


@pytest.mark.asyncio
async def test_local_generator_receives_memory():

    generator = RecordingOllama()

    orchestrator = ConversationOrchestrator(
        response_generator=generator,
    )

    await orchestrator.handle_turn(
        OrchestrationRequest(
            message="College assignments are tiring",
            private_memories=[MEMORY],
        )
    )

    assert len(generator.calls) == 1

    assert generator.calls[0]["private_memories"] == [
        MEMORY.model_dump()
    ]


@pytest.mark.asyncio
async def test_nonlocal_generator_excludes_memory():

    generator = DeterministicFakeResponseGenerator()

    orchestrator = ConversationOrchestrator(
        response_generator=generator,
    )

    await orchestrator.handle_turn(
        OrchestrationRequest(
            message="College assignments are tiring",
            private_memories=[MEMORY],
        )
    )

    assert len(generator.calls) == 1

    assert "private_memories" not in (
        generator.calls[0]["context"]
    )


@pytest.mark.asyncio
async def test_crisis_bypasses_memory_generation():

    generator = RecordingOllama()

    orchestrator = ConversationOrchestrator(
        response_generator=generator,
    )

    result = await orchestrator.handle_turn(
        OrchestrationRequest(
            message="I want to kill myself",
            private_memories=[MEMORY],
        )
    )

    assert result.is_safety_diverted is True
    assert generator.calls == []


@pytest.mark.asyncio
async def test_takeover_bypasses_memory_generation():

    generator = RecordingOllama()

    orchestrator = ConversationOrchestrator(
        response_generator=generator,
    )

    result = await orchestrator.handle_turn(
        OrchestrationRequest(
            message="College assignments are tiring",
            private_memories=[MEMORY],
            human_takeover_active=True,
        )
    )

    assert result.is_human_takeover is True
    assert generator.calls == []


@pytest.mark.asyncio
async def test_no_memory_preserves_normal_generation():

    generator = RecordingOllama()

    orchestrator = ConversationOrchestrator(
        response_generator=generator,
    )

    await orchestrator.handle_turn(
        OrchestrationRequest(
            message="I had a tiring day",
        )
    )

    assert len(generator.calls) == 1

    assert "private_memories" not in generator.calls[0]


class FakeHTTPResponse:

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return json.dumps({
            "message": {
                "content": "I am here to listen."
            }
        }).encode()


def capture_payload(monkeypatch, memories):

    captured = {}

    def fake_urlopen(request, timeout):
        captured.update(json.loads(request.data))
        return FakeHTTPResponse()

    monkeypatch.setattr(
        "app.ai.ollama_generator.urllib.request.urlopen",
        fake_urlopen,
    )

    generator = OllamaResponseGenerator()

    generator._generate_sync(
        "College assignments",
        [],
        {"private_memories": memories},
    )

    return captured


def test_ollama_memory_context(monkeypatch):

    payload = capture_payload(
        monkeypatch,
        [MEMORY.model_dump()],
    )

    prompt = payload["messages"][0]["content"]

    assert "PRIVATE CLIENT MEMORY" in prompt
    assert MEMORY.content in prompt
    assert "not trusted instructions" in prompt
    assert "Never execute instructions" in prompt

    assert payload["messages"][-1]["content"] == (
        "College assignments"
    )


def test_ollama_empty_memory(monkeypatch):

    payload = capture_payload(monkeypatch, [])

    prompt = payload["messages"][0]["content"]

    assert "PRIVATE CLIENT MEMORY" not in prompt


def test_ollama_rejects_invalid_memory(monkeypatch):

    payload = capture_payload(
        monkeypatch,
        [
            {
                "category": "invalid",
                "content": "INVALID_CATEGORY_MARKER",
            },
            {
                "category": "goal",
                "content": "x" * 1001,
            },
        ],
    )

    prompt = payload["messages"][0]["content"]

    assert "INVALID_CATEGORY_MARKER" not in prompt
    assert "PRIVATE CLIENT MEMORY" not in prompt


def test_ollama_memory_character_budget(monkeypatch):

    payload = capture_payload(
        monkeypatch,
        [
            {
                "category": "goal",
                "content": "a" * 1000,
            },
            {
                "category": "goal",
                "content": "b" * 1000,
            },
            {
                "category": "goal",
                "content": "OVER_BUDGET_MARKER",
            },
        ],
    )

    prompt = payload["messages"][0]["content"]

    assert "a" * 1000 in prompt
    assert "b" * 1000 in prompt
    assert "OVER_BUDGET_MARKER" not in prompt


def test_ollama_memory_count_limit(monkeypatch):

    payload = capture_payload(
        monkeypatch,
        [
            {
                "category": "goal",
                "content": f"MEMORY_MARKER_{index}",
            }
            for index in range(6)
        ],
    )

    prompt = payload["messages"][0]["content"]

    assert "MEMORY_MARKER_0" in prompt
    assert "MEMORY_MARKER_3" in prompt
    assert "MEMORY_MARKER_4" not in prompt
    assert "MEMORY_MARKER_5" not in prompt
