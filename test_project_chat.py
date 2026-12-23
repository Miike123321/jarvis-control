import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from project_chat import ProjectChat
from storyboard import Storyboards


class StubGate:
    def run(self,*,author,candidate,author_prompt,validate,**kwargs):
        from quality_review import Outcome
        try:return Outcome(True,candidate,validate(candidate),{"status":"passed","author":"codex","reviewer":"gemini","attempts":1})
        except (ValueError,KeyError,TypeError) as e:return Outcome(False,"",None,{"status":"blocked","reason":str(e),"issues":[]})
class ProjectChatTests(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.p = Path(self.t.name)
        self.calls = []
        self.response_fn = lambda prompt: {"status": "response_ready", "response": "Тестовый ответ"}

        def runner(job, root, cli, subscription_verified):
            self.calls.append(job.prompt)
            return self.response_fn(job.prompt)

        self.s = ProjectChat(
            self.p / "chat.sqlite",
            self.p / "queue.sqlite",
            runner=runner,gate=StubGate(),verify=lambda p:"codex",
            locate=lambda name: "codex",
            auth=lambda args: subprocess.CompletedProcess(args, 0, "Logged in using ChatGPT", ""),
        )
        self.sb = Storyboards(self.p / "chat.sqlite")

    def tearDown(self):
        self.t.cleanup()

    def _run_msg(self, project_id, req_id, message, ctx=None):
        self.s.submit(project_id, req_id, message, ctx or {"name": "Synthetic"})
        self.s.drain()
        return next(m for m in self.s.view(project_id) if m["id"] == req_id)

    def test_project_context_and_idempotency(self):
        x = self.s.submit("1", "request-1", "Question", {"name": "Synthetic", "brief": "Important brief text"})
        self.assertEqual(self.s.submit("1", "request-1", "Question", {"name": "Synthetic", "brief": "Important brief text"}), x)
        self.s.drain()
        self.assertEqual(len(self.calls), 1)
        self.assertIn("Synthetic", self.calls[0])
        self.assertIn("Important brief text", self.calls[0])
        self.assertEqual(self.s.view("1")[0]["answer"], "Тестовый ответ")
        self.assertEqual(self.s.view("2"), [])
        self.s.drain()
        self.assertEqual(len(self.calls), 1)

    def test_failed_provider_does_not_repeat(self):
        self.s.runner = lambda *a, **k: {"status": "blocked"}
        self.s.submit("1", "r2", "Question", {"name": "Synthetic"})
        self.s.drain()
        self.assertEqual(self.s.view("1")[0]["status"], "blocked")
        self.s.drain()
        self.assertEqual(self.s.view("1")[0]["status"], "blocked")

    def test_storyboard_create_and_edit_preserves_history_and_invalidates_approval(self):
        create_payload = {
            "answer": "Создал черновик из двух слайдов.",
            "title": "План релиза",
            "audience": "Команда",
            "slides": [
                {"title": "Проблема", "content": "Старый текст", "visual": "Схема", "sources": ["https://example.org/spec"]},
                {"title": "Решение", "content": "Черновик", "visual": "Таблица", "sources": []},
            ],
        }
        self.response_fn = lambda prompt: {"status": "response_ready", "response": json.dumps(create_payload, ensure_ascii=False)}
        msg1 = self._run_msg(
            "1",
            "sb-req-1",
            "Создай презентацию по https://example.org/spec",
            {"name": "Demo", "brief": "Release scope"},
        )
        self.assertEqual(msg1["status"], "done")
        self.assertEqual(msg1["artifact"]["kind"], "storyboard")
        sb_id = msg1["artifact"]["id"]
        self.assertEqual(msg1["artifact"]["revision"], 1)
        self.assertEqual(len(self.sb.list("1")), 1)
        self.assertEqual(self.sb.list("1")[0]["id"], sb_id)
        self.assertEqual(self.sb.list("2"), [])

        # Repeat submit/drain does not duplicate storyboard
        self.s.submit("1", "sb-req-1", "Создай презентацию по https://example.org/spec", {"name": "Demo", "brief": "Release scope"})
        self.s.drain()
        self.assertEqual(len(self.sb.list("1")), 1)
        self.assertEqual(len(self.calls), 1)

        # Approve rev 1, then edit slide 2 via chat
        self.sb.approve(sb_id, 1)
        edit_payload = {
            "answer": "Обновил второй слайд.",
            "operations": [
                {"op": "edit_slide", "slide_number": 2, "patch": {"content": "Обновлённое решение"}},
            ],
        }
        self.response_fn = lambda prompt: {"status": "response_ready", "response": json.dumps(edit_payload, ensure_ascii=False)}
        msg2 = self._run_msg("1", "sb-req-2", "Измени второй слайд в презентации")
        self.assertIn("План релиза", self.calls[-1])
        self.assertIn('"revision": 1', self.calls[-1])
        self.assertEqual(msg2["artifact"]["id"], sb_id)
        self.assertEqual(msg2["artifact"]["revision"], 2)
        self.assertEqual(msg2["artifact"]["previous_revision"], 1)
        saved = self.sb.get(sb_id)
        self.assertEqual(saved["revision"], 2)
        self.assertIsNone(saved["approved_revision"])
        self.assertEqual(saved["slides"][1]["content"], "Обновлённое решение")
        self.assertEqual(saved["slides"][0]["sources"], ["https://example.org/spec"])
        self.assertEqual([h["revision"] for h in self.sb.history(sb_id)], [1, 2])

    def test_diagram_create_and_edit_links_previous_revision(self):
        create_dg = {
            "answer": "Нарисовал схему.",
            "title": "Поток заявки",
            "diagram_kind": "bpmn",
            "nodes": [
                {"id": "a", "kind": "start", "label": "Старт", "x": 0, "y": 0},
                {"id": "b", "kind": "action", "label": "Обработка", "x": 150, "y": 0},
            ],
            "edges": [{"id": "e1", "from": "a", "to": "b", "label": "далее"}],
        }
        self.response_fn = lambda prompt: {"status": "response_ready", "response": json.dumps(create_dg, ensure_ascii=False)}
        m1 = self._run_msg("1", "dg-req-1", "Нарисуй схему процесса")
        self.assertEqual(m1["artifact"]["kind"], "diagram")
        dg_id = m1["artifact"]["id"]
        self.assertEqual(m1["artifact"]["revision"], 1)

        edit_dg = {
            "answer": "Добавил блок проверки.",
            "operations": [
                {"op": "upsert_node", "value": {"id": "c", "kind": "decision", "label": "Проверка", "x": 300, "y": 0}},
                {"op": "upsert_edge", "value": {"id": "e2", "from": "b", "to": "c", "label": "ок?"}},
            ],
        }
        self.response_fn = lambda prompt: {"status": "response_ready", "response": json.dumps(edit_dg, ensure_ascii=False)}
        m2 = self._run_msg("1", "dg-req-2", "Добавь блок Проверка в схему")
        self.assertEqual(m2["artifact"]["id"], dg_id)
        self.assertEqual(m2["artifact"]["revision"], 2)
        self.assertEqual(m2["artifact"]["previous_revision"], 1)
        self.assertIn("Поток заявки", self.calls[-1])
        self.assertEqual(len(self.s.get_diagram("1", dg_id)["graph"]["nodes"]), 3)
        hist = self.s.diagram_history("1", dg_id)
        self.assertEqual([(h["revision"], h["previous_revision"]) for h in hist], [(1, None), (2, 1)])

    def test_negation_quotation_and_discussion_do_not_mutate(self):
        for idx, text in enumerate([
            "Не создавай презентацию, просто обсудим идеи",
            'В письме написали "создай презентацию" — что это значит?',
            "Как лучше нарисовать схему процесса?",
        ]):
            self.response_fn = lambda prompt: {"status": "response_ready", "response": "Обычный ответ без записи"}
            m = self._run_msg("1", f"neg-{idx}", text)
            self.assertIsNone(m["artifact"])
        self.assertEqual(self.sb.list("1"), [])

    def test_ambiguous_kind_multiple_drafts_and_forbidden_actions(self):
        # Both artifact types mentioned -> asks without calling model
        m_kind = self._run_msg("1", "amb-kind", "Создай презентацию и нарисуй схему")
        self.assertIsNone(m_kind["artifact"])
        self.assertEqual(len(self.calls), 0)

        # Forbidden delete/publish -> refuses without calling model
        m_del = self._run_msg("1", "forb-1", "Удали презентацию")
        self.assertIsNone(m_del["artifact"])
        self.assertEqual(len(self.calls), 0)

        # Multiple drafts -> asks which one without calling model
        self.sb.create("1", "Первая", [{"title": "Слайд 1"}])
        self.sb.create("1", "Вторая", [{"title": "Слайд 1"}])
        m_amb = self._run_msg("1", "amb-target", "Измени второй слайд презентации")
        self.assertIsNone(m_amb["artifact"])
        self.assertIn("Первая", m_amb["answer"])
        self.assertEqual(len(self.calls), 0)

    def test_malformed_json_unknown_fields_and_invalid_graph_no_mutation(self):
        # Malformed JSON
        self.response_fn = lambda prompt: {"status": "response_ready", "response": "не json вообще"}
        m1 = self._run_msg("1", "bad-json", "Создай презентацию")
        self.assertIsNone(m1["artifact"])
        self.assertEqual(self.sb.list("1"), [])

        # Unknown / provider-supplied ID field
        bad_sb = {
            "answer": "ok",
            "id": "evil-id",
            "title": "Demo",
            "audience": "",
            "slides": [{"title": "S1", "content": "", "visual": "", "sources": []}],
        }
        self.response_fn = lambda prompt: {"status": "response_ready", "response": json.dumps(bad_sb)}
        m2 = self._run_msg("1", "bad-field", "Создай презентацию")
        self.assertIsNone(m2["artifact"])
        self.assertEqual(self.sb.list("1"), [])

        # Dangling edge in diagram
        bad_dg = {
            "answer": "ok",
            "title": "Bad",
            "diagram_kind": "bpmn",
            "nodes": [{"id": "a", "kind": "start", "label": "Start", "x": 0, "y": 0}],
            "edges": [{"id": "e1", "from": "a", "to": "missing", "label": ""}],
        }
        self.response_fn = lambda prompt: {"status": "response_ready", "response": json.dumps(bad_dg)}
        m3 = self._run_msg("1", "bad-dg", "Нарисуй схему")
        self.assertIsNone(m3["artifact"])

    def test_no_fake_sources_rejected(self):
        payload = {
            "answer": "ok",
            "title": "Sources test",
            "audience": "",
            "slides": [{"title": "S1", "content": "", "visual": "", "sources": ["https://fake.example/made-up"]}],
        }
        self.response_fn = lambda prompt: {"status": "response_ready", "response": json.dumps(payload)}
        m = self._run_msg("1", "fake-src", "Создай презентацию по https://example.org/real")
        self.assertIsNone(m["artifact"])
        self.assertIn("неподтверждённая ссылка", m["answer"])
        self.assertEqual(self.sb.list("1"), [])

    def test_cross_project_target_refused(self):
        other = self.sb.create("2", "Чужая презентация", [{"title": "С1"}, {"title": "С2"}])
        m = self._run_msg("1", "cross-1", f"Измени второй слайд в {other['id']}")
        self.assertIsNone(m["artifact"])
        self.assertEqual(self.sb.get(other["id"])["revision"], 1)
        self.assertEqual(len(self.calls), 0)

    def test_revision_conflict_does_not_overwrite(self):
        draft = self.sb.create("1", "Совместная", [{"title": "С1"}, {"title": "С2", "content": "Исходник"}])

        def concurrent_runner(prompt):
            # Simulate concurrent manual edit while provider is running
            self.sb.edit_slide(draft["id"], draft["slides"][1]["id"], 1, {"content": "Ручная правка"})
            return {
                "status": "response_ready",
                "response": json.dumps({
                    "answer": "Пытался обновить.",
                    "operations": [{"op": "edit_slide", "slide_number": 2, "patch": {"content": "Перезапись"}}],
                }, ensure_ascii=False),
            }

        self.response_fn = concurrent_runner
        m = self._run_msg("1", "conflict-1", "Измени второй слайд презентации")
        self.assertIsNone(m["artifact"])
        self.assertIn("Конфликт версий", m["answer"])
        saved = self.sb.get(draft["id"])
        self.assertEqual(saved["revision"], 2)
        self.assertEqual(saved["slides"][1]["content"], "Ручная правка")



    def test_direct_commands_only_and_conditional(self):
        for prompt in ["Создай презентацию, если заказчик не возражает","Если будет время, создай презентацию","Мне сказали: создай презентацию","Он попросил создать презентацию","В следующий раз создай презентацию","Потом нарисуй схему"]:
            self.assertIsNone(ProjectChat.detect_intent(prompt),prompt)
        self.assertEqual(ProjectChat.detect_intent("Пожалуйста, создай презентацию")["kind"],"storyboard")

    def test_large_storyboard_selected_slide_bounded(self):
        slides=[{"title":"Слайд "+str(i),"content":"A"*6000,"visual":"B"*4000} for i in range(50)]
        slides[1]={"title":"Целевой","content":"Старое","visual":"Схема"}
        d=self.sb.create("1","Большая",slides)
        self.response_fn=lambda prompt:{"status":"response_ready","response":json.dumps({"answer":"OK","operations":[{"op":"edit_slide","slide_number":2,"patch":{"content":"Новое"}}]})}
        m=self._run_msg("1","large-edit","Измени второй слайд презентации",{"name":"Synthetic","brief":"B"*2500})
        self.assertLessEqual(len(self.calls[-1]),12000)
        self.assertEqual(m["artifact"]["revision"],2)
        self.assertEqual(self.sb.get(d["id"])["slides"][1]["content"],"Новое")
        self.assertEqual(self.sb.get(d["id"])["slides"][0]["content"],"A"*6000)

    def test_single_slide_cannot_mutate_other_slide(self):
        d=self.sb.create("1","Два", [{"title":"Первый"},{"title":"Второй"}])
        self.response_fn=lambda prompt:{"status":"response_ready","response":json.dumps({"answer":"OK","operations":[{"op":"edit_slide","slide_number":1,"patch":{"content":"Перезапись"}}]})}
        m=self._run_msg("1","scope-edit","Измени второй слайд презентации")
        self.assertIsNone(m["artifact"])
        self.assertEqual(self.sb.get(d["id"])["revision"],1)

    def test_queue_failure_does_not_erase_committed_answer(self):
        from unittest.mock import patch
        from durable_tasks import DurableTasks
        self.response_fn=lambda prompt:{"status":"response_ready","response":json.dumps({"answer":"OK","title":"Демо","slides":[{"title":"Слайд"}]})}
        with patch.object(DurableTasks,"finish",side_effect=ValueError("stale")):
            m=self._run_msg("1","ack-fail","Создай презентацию")
        self.assertEqual(m["status"],"done")
        self.assertIsNotNone(m["artifact"])
        self.assertEqual(len(self.sb.list("1")),1)

    def test_cancelled_queue_cannot_apply_late_result(self):
        from durable_tasks import DurableTasks
        def runner(prompt):
            q=DurableTasks(str(self.s.queue_path))
            try:q.cancel(task["task_id"])
            finally:q.close()
            return {"status":"response_ready","response":json.dumps({"answer":"OK","title":"Демо","slides":[{"title":"Слайд"}]})}
        self.response_fn=runner
        task=self.s.submit("1","cancelled","Создай презентацию",{"name":"Synthetic"})
        self.s.drain()
        self.assertEqual(self.sb.list("1"),[])
        self.assertEqual(self.s.view("1")[0]["status"],"blocked")

if __name__ == "__main__":
    unittest.main()
