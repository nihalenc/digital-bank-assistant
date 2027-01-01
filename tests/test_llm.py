from types import SimpleNamespace

import httpx2
import pytest
from google.genai import errors, types

from bank_assistant.config import Settings
from bank_assistant.llm import GeminiClient, LLMError, QuotaError, Tool

TOOL = Tool("belge_ara", "Arar.", {"type": "object", "properties": {}})


class FakeModels:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.requests = []

    def generate_content(self, model, contents, config):
        self.requests.append((list(contents), config))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return SimpleNamespace(candidates=[SimpleNamespace(content=reply)])

    def embed_content(self, model, contents, config):
        self.requests.append(contents)
        return SimpleNamespace(embeddings=[SimpleNamespace(values=[1.0, 2.0])])


def client_with(*replies):
    client = GeminiClient(Settings(llm_model="model", gemini_api_key="key"))
    models = FakeModels(*replies)
    client.client = SimpleNamespace(models=models)
    return client, models


def content(*parts):
    return types.Content(role="model", parts=list(parts))


CALL = types.Part(function_call=types.FunctionCall(id="c1", name="belge_ara", args={"a": "b"}),
                  thought_signature=b"signature")


def test_tool_call_and_its_result_go_back_to_the_model():
    client, models = client_with(content(CALL), content(types.Part(text="Cevap")))
    conversation = client.start("talimat", [TOOL], [("eski soru", "eski cevap")], "soru")
    reply = conversation.next("ANY")
    assert (reply.calls[0].name, reply.calls[0].arguments) == ("belge_ara", {"a": "b"})

    conversation.add_results([(reply.calls[0], "sonuç metni")])
    assert conversation.next("AUTO").text == "Cevap"

    sent = models.requests[1][0]
    assert [item.role for item in sent] == ["user", "model", "user", "model", "user"]
    assert sent[3].parts[0].thought_signature == b"signature"
    result = sent[4].parts[0].function_response
    assert (result.id, result.response) == ("c1", {"sonuc": "sonuç metni"})


def test_private_thoughts_are_not_shown():
    client, _ = client_with(content(types.Part(text="düşünce", thought=True), types.Part(text="Cevap")))
    assert client.start("t", [TOOL], [], "s").next("AUTO").text == "Cevap"


@pytest.mark.parametrize("failure, kind, message", [
    (errors.ClientError(429, {"error": {"message": "quota"}}), QuotaError, "sınırına ulaşıldı"),
    (errors.ServerError(503, {"error": {"message": "busy"}}), LLMError, "kod 503"),
    (httpx2.ConnectError("refused"), LLMError, "ulaşılamadı"),
])
def test_failures_give_a_clear_message(failure, kind, message):
    client, _ = client_with(failure)
    with pytest.raises(kind, match=message):
        client.start("t", [TOOL], [], "s").next("AUTO")


def test_embedding_requests_carry_the_task():
    client, models = client_with()
    client.embed_query("kayıp kart")
    client.embed_document("Ücret Tarifesi", "250 TL")
    assert models.requests == ["task: question answering | query: kayıp kart",
                               "title: Ücret Tarifesi | text: 250 TL"]
