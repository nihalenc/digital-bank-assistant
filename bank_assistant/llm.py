"""The only file that talks to Gemini. Switching models or providers changes only this file."""

from collections.abc import Callable
from dataclasses import dataclass, field

import httpx2
from google import genai
from google.genai import errors, types

from bank_assistant.config import EMBEDDING_MODEL, EMBEDDING_SIZE, Settings

TIMEOUT_SECONDS = 40


class LLMError(RuntimeError):
    """The model could not answer. The message is Turkish because users see it."""


class QuotaError(LLMError):
    """The free usage limit is reached; waiting helps."""


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict  # JSON schema


@dataclass(frozen=True)
class ToolCall:
    name: str
    arguments: dict
    id: str | None = None


@dataclass(frozen=True)
class Reply:
    text: str = ""
    calls: list[ToolCall] = field(default_factory=list)


class Conversation:
    """One question: the model may ask for tools several times before it answers."""

    def __init__(self, send: Callable, instructions: str, tools: list[Tool],
                 history: list[tuple[str, str]], question: str):
        self._send = send
        self._instructions = instructions
        self._tools = [types.Tool(function_declarations=[
            types.FunctionDeclaration(
                name=tool.name, description=tool.description,
                parameters_json_schema=tool.parameters,
            ) for tool in tools
        ])]
        self._contents: list[types.Content] = []
        for old_question, old_answer in history:
            self._contents.append(_text("user", old_question))
            self._contents.append(_text("model", old_answer))
        self._contents.append(_text("user", question))

    def next(self, mode: str) -> Reply:
        """mode: ANY forces a tool call, AUTO lets the model choose, NONE forces text."""
        response = self._send(self._contents, types.GenerateContentConfig(
            system_instruction=self._instructions,
            tools=self._tools,
            tool_config=types.ToolConfig(
                function_calling_config=types.FunctionCallingConfig(mode=mode)
            ),
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        ))
        content = response.candidates[0].content if response.candidates else None
        if content is None or not content.parts:
            return Reply()
        # Gemini 3 needs its reply back unchanged: it carries encrypted "thought signatures".
        self._contents.append(content)
        calls = [
            ToolCall(part.function_call.name, dict(part.function_call.args or {}),
                     part.function_call.id)
            for part in content.parts if part.function_call
        ]
        text = "".join(part.text for part in content.parts if part.text and not part.thought)
        return Reply(text.strip(), calls)

    def add_results(self, results: list[tuple[ToolCall, str]]) -> None:
        self._contents.append(types.Content(role="user", parts=[
            types.Part(function_response=types.FunctionResponse(
                id=call.id, name=call.name, response={"sonuc": result}
            )) for call, result in results
        ]))


def _text(role: str, text: str) -> types.Content:
    return types.Content(role=role, parts=[types.Part(text=text)])


class GeminiClient:
    def __init__(self, settings: Settings):
        self.model = settings.llm_model
        self.client = genai.Client(
            api_key=settings.require_api_key(),
            http_options=types.HttpOptions(
                timeout=TIMEOUT_SECONDS * 1000,
                # Retry only server faults. Retrying a full quota (429) would waste it.
                retry_options=types.HttpRetryOptions(
                    attempts=3, http_status_codes=[500, 502, 503, 504]
                ),
            ),
        )

    def start(self, instructions: str, tools: list[Tool], history: list[tuple[str, str]],
              question: str) -> Conversation:
        return Conversation(self._send, instructions, tools, history, question)

    def _send(self, contents: list, config: types.GenerateContentConfig):
        return self._guard(lambda: self.client.models.generate_content(
            model=self.model, contents=contents, config=config
        ))

    # gemini-embedding-2 reads the task from these prefixes instead of a parameter.

    def embed_query(self, query: str) -> list[float]:
        return self._embed(f"task: question answering | query: {query}")

    def embed_document(self, title: str, text: str) -> list[float]:
        return self._embed(f"title: {title} | text: {text}")

    def _embed(self, text: str) -> list[float]:
        # One text per request: this model merges a list of texts into a single vector.
        response = self._guard(lambda: self.client.models.embed_content(
            model=EMBEDDING_MODEL, contents=text,
            config=types.EmbedContentConfig(output_dimensionality=EMBEDDING_SIZE),
        ))
        return response.embeddings[0].values

    @staticmethod
    def _guard(request: Callable):
        """Translate every API and network failure into one kind of error."""
        try:
            return request()
        except errors.APIError as error:
            if error.code == 429:
                raise QuotaError(
                    "Dil modelinin ücretsiz kullanım sınırına ulaşıldı. Biraz sonra tekrar dene."
                ) from error
            raise LLMError(f"Dil modeli hata verdi (kod {error.code}).") from error
        except httpx2.HTTPError as error:
            raise LLMError("Dil modeline ulaşılamadı. İnternet bağlantını kontrol et.") from error
