"""Offline checks for prompt pairing, invalid histories and streamed responses."""

import json
import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from backend.main import app
from backend.reactions import DEEPSEEK, ROUTER_URL, World


def stream(*parts):
    return httpx.Response(200, text="".join(
        "data: " + (json.dumps(part) if isinstance(part, dict) else part) + "\n\n"
        for part in parts
    ))


def piece(text, reason=None):
    return {"choices": [{"delta": {"content": text}, "finish_reason": reason}]}


class ReactionsTest(unittest.TestCase):
    def test_pairs(self):
        world = World()
        self.assertEqual(len(world.documents), 18)
        count = 0
        for scene_id, scene in world.scenes.items():
            for event in scene["events"]:
                count += 1
                history = [event["id"]]
                prompt, empty = world.messages(scene_id, history, False)
                rag, ids = world.messages(scene_id, history, True)
                self.assertEqual(empty, [])
                self.assertTrue(set(scene["fact_ids"]).issubset(ids))
                self.assertEqual(len(ids), 2)
                by_id = {doc["id"]: doc["text"] for doc in scene["documents"]}
                extra = "\nСведения из базы знаний мира:\n" + "\n".join("— " + by_id[i] for i in ids)
                self.assertIn(extra, rag[1]["content"])
                rag[1]["content"] = rag[1]["content"].replace(extra, "")
                self.assertEqual(prompt, rag)
        self.assertEqual(count, 12)

    def setUp(self):
        config = patch.dict("os.environ", {
            "NPC_MODEL_URL": ROUTER_URL, "NPC_MODEL": DEEPSEEK, "NPC_MODEL_API_KEY": "test",
        })
        config.start()
        self.addCleanup(config.stop)
        self.client = self.enterContext(TestClient(app))
        self.body = {"scene_id": "archive", "mode": "rag", "history": ["helped"]}

    def post(self, result):
        async def handler(request):
            self.request = json.loads(request.content)
            if isinstance(result, Exception):
                raise result
            return result
        model = app.state.model
        async def simulate(messages, seed):
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
                with patch.object(model, "client", client):
                    return await generate(messages, seed)
        generate = model.generate
        with patch.object(model, "generate", simulate):
            return self.client.post("/v1/reactions", json=self.body)

    def test_bad_history(self):
        self.assertEqual(self.client.get("/v1/scenes/missing").status_code, 404)
        for history in [["unknown"], ["helped", "betrayed"], ["helped", "helped"]]:
            res = self.client.post("/v1/reactions", json={**self.body, "history": history})
            self.assertEqual(res.status_code, 422)

    def test_complete(self):
        response = self.post(stream(piece("До "), piece("рассвета.", "stop"),
                                    {"choices": [], "usage": {"completion_tokens": 5}}, "[DONE]"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["reaction"], "До рассвета.")
        self.assertEqual(response.json()["output_tokens"], 5)
        self.assertEqual(self.request["model"], DEEPSEEK)
        self.assertEqual(self.request["reasoning"], {"enabled": False})
        self.assertNotIn("cache_prompt", self.request)

    def test_reject_incomplete(self):
        for response in [stream(piece("Открыт")), stream(piece("Нет", "stop")),
                         stream(piece("Да"), "[DONE]"), stream(piece("Да", "length"), "[DONE]"),
                         stream({"choices": None}), stream({"choices": [None]}),
                         stream(piece("", "stop"), "[DONE]"), stream("broken"),
                         httpx.ConnectError("offline")]:
            self.assertEqual(self.post(response).status_code, 502)
        self.assertEqual(self.post(httpx.ReadTimeout("timeout")).status_code, 504)

    def test_failure_details(self):
        truncated = self.post(stream(piece("Текст", "length"), "[DONE]"))
        self.assertEqual(truncated.status_code, 502)
        self.assertIn("лимит токенов", truncated.json()["detail"])
        error = self.post(httpx.Response(429, text="provider details"))
        self.assertEqual(error.status_code, 502)
        self.assertIn("429", error.json()["detail"])
        self.assertNotIn("provider details", error.text)


if __name__ == "__main__":
    unittest.main()
