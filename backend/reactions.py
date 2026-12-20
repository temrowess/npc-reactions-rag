import json
import os
import re
from collections.abc import Sequence
from pathlib import Path
from time import perf_counter

import httpx
from langchain_core.documents import Document
from langchain_core.prompts import ChatPromptTemplate
from rank_bm25 import BM25Okapi


DATA = Path(__file__).parent / "data" / "scenes.json"
ROUTER_URL = "https://routerai.ru/api/v1"
DEEPSEEK = "deepseek/deepseek-v4.1-flash-1214"


class TokenLimitReached(ValueError):
    """The provider explicitly ended generation at the output limit."""


SYSTEM = (
    "Ты озвучиваешь NPC русскоязычной визуальной новеллы. "
    "Ответь от лица персонажа двумя короткими фразами. "
    "Первой фразой отреагируй на конкретный поступок игрока из истории: "
    "назови, что он сделал, и передай отношение NPC. "
    "Второй фразой ответь на текущий вопрос игрока. Не придумывай имена, "
    "правила, время или числа, если их нет в предоставленных сведениях. "
    "При неизвестном факте скажи об этом естественно, от лица персонажа."
)
PROMPT = ChatPromptTemplate.from_messages([
    ("system", SYSTEM),
    ("human", (
        "Персонаж: {character}. {persona}\n"
        "Сцена: {setting}\n"
        "История действий игрока: {history}\n"
        "Текущее действие: {action}{reference}\n"
        "Реплика персонажа: сначала реакция на прошлый поступок, затем ответ на текущее действие."
    )),
])


def tokenize(text: str) -> list[str]:
    return re.findall(r"[а-яa-z0-9]+", text.casefold().replace("ё", "е"))


class World:
    def __init__(self, path: Path = DATA):
        self.scenes = {row["id"]: row for row in json.loads(path.read_text(encoding="utf-8"))}
        self.documents = [
            Document(page_content=doc["text"], metadata={"id": doc["id"], "scene": scene["id"]})
            for scene in self.scenes.values()
            for doc in scene["documents"]
        ]
        self.index = BM25Okapi([tokenize(doc.page_content) for doc in self.documents])

    def search(self, scene_id: str, query: str, limit: int = 2) -> list[Document]:
        scores = self.index.get_scores(tokenize(query))
        positions = [
            index for index, document in enumerate(self.documents)
            if document.metadata["scene"] == scene_id and scores[index] > 0
        ]
        positions.sort(key=lambda index: (-scores[index], self.documents[index].metadata["id"]))
        return [self.documents[index] for index in positions[:limit]]

    def messages(self, scene_id: str, event_ids: Sequence[str], use_rag: bool):
        scene = self.scenes[scene_id]
        events = {event["id"]: event["description"] for event in scene["events"]}
        history = " ".join(events[event] for event in event_ids) or "Предыдущих действий нет."
        query = " ".join((scene["character"], scene["setting"], scene["action"], history))
        sources = self.search(scene_id, query) if use_rag else []
        reference = (
            "\nСведения из базы знаний мира:\n" +
            "\n".join(f"— {document.page_content}" for document in sources)
        ) if sources else ""
        prompt = PROMPT.invoke({
            "character": scene["character"], "persona": scene["persona"],
            "setting": scene["setting"], "history": history,
            "action": scene["action"], "reference": reference,
        })
        messages = [
            {"role": "system" if message.type == "system" else "user", "content": message.content}
            for message in prompt.to_messages()
        ]
        return messages, [document.metadata["id"] for document in sources]


class LanguageModel:
    def __init__(self, client: httpx.AsyncClient):
        self.client = client
        self.base_url = os.getenv("NPC_MODEL_URL", "http://127.0.0.1:17745/v1").rstrip("/")
        self.model = os.getenv("NPC_MODEL", "gemma-4-e4b")
        self.api_key = os.getenv("NPC_MODEL_API_KEY")
        if self.base_url == ROUTER_URL and (self.model != DEEPSEEK or not self.api_key):
            raise ValueError("RouterAI requires the selected DeepSeek model and its API key")

    async def generate(self, messages: list[dict[str, str]], seed: int) -> dict:
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        body = {
            "model": self.model, "messages": messages, "max_tokens": 96,
            "temperature": 0.0, "seed": seed, "stream": True,
            "stream_options": {"include_usage": True},
        }
        if self.base_url.startswith(("http://127.0.0.1:", "http://localhost:")):
            body.update(cache_prompt=False, timings_per_token=True,
                        chat_template_kwargs={"enable_thinking": False})
        elif self.base_url == ROUTER_URL:
            body["reasoning"] = {"enabled": False}
        started = perf_counter()
        first_ms = None
        text = []
        usage = {}
        timings = {}
        finish = None
        done = False
        async with self.client.stream(
            "POST", f"{self.base_url}/chat/completions", json=body, headers=headers
        ) as stream:
            stream.raise_for_status()
            async for line in stream.aiter_lines():
                if not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if payload == "[DONE]":
                    done = True
                    break
                event = json.loads(payload)
                if not isinstance(event, dict) or event.get("error"):
                    raise ValueError("Model returned an error")
                if not isinstance(event.get("choices", []), list):
                    raise ValueError("Invalid model response")
                usage = event.get("usage") or usage
                timings = event.get("timings") or timings
                if not isinstance(usage, dict) or not isinstance(timings, dict):
                    raise ValueError("Invalid stream metrics")
                for choice in event.get("choices", []):
                    if not isinstance(choice, dict) or not isinstance(choice.get("delta", {}), dict):
                        raise ValueError("Invalid model choice")
                    finish = choice.get("finish_reason") or finish
                    piece = choice.get("delta", {}).get("content")
                    if piece is not None and not isinstance(piece, str):
                        raise ValueError("Invalid text fragment")
                    if piece:
                        if first_ms is None:
                            first_ms = (perf_counter() - started) * 1000
                        text.append(piece)
        reaction = "".join(text).strip().strip('«»"').strip()
        if finish == "length":
            raise TokenLimitReached("Model output token limit reached")
        if not done or finish != "stop" or not reaction:
            raise ValueError("The model returned an incomplete or empty reaction")
        return {
            "reaction": reaction,
            "model": self.model,
            "first_token_ms": round(first_ms, 2),
            "generation_ms": round((perf_counter() - started) * 1000, 2),
            "input_tokens": usage.get("prompt_tokens"),
            "output_tokens": usage.get("completion_tokens"),
            "prefill_tok_s": timings.get("prompt_per_second"),
            "decode_tok_s": timings.get("predicted_per_second"),
            "finish_reason": finish,
        }
