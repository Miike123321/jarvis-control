import json,tempfile,subprocess,unittest
from pathlib import Path
from quality_review import Gate,should_review_text
from project_chat import ProjectChat
from storyboard import Storyboards
def review(block=False,owner=False):
 return json.dumps({"needs_owner":owner,"issues":[{"severity":"block","fragment":"Draft","reason":"Не соответствует подтверждённой цели"}] if block else []},ensure_ascii=False)
class GateTests(unittest.TestCase):
 def runner(self,outputs,calls):
  def run(job,root,cli,subscription_verified):
   calls.append((job.provider,job.effort,job.prompt));return {"status":"response_ready","response":outputs.pop(0)}
  return run
 def test_repair_once_cross_provider(self):
  calls=[];g=Gate(self.runner([review(True),"Fixed",review()],calls),verify=lambda p:p)
  o=g.run(author="codex",candidate="Draft",author_prompt="Task",validate=lambda v:v)
  self.assertTrue(o.approved);self.assertEqual(o.candidate,"Fixed");self.assertEqual(o.audit["attempts"],2)
  self.assertEqual([x[:2] for x in calls],[("gemini","high"),("codex",None),("gemini","high")]);self.assertEqual(len(o.audit["history"]),2)
 def test_second_failure_and_owner_gap(self):
  for outputs,expected in [([review(True),"Fixed",review(True)],3),([review(True,True)],1)]:
   calls=[];o=Gate(self.runner(outputs,calls),verify=lambda p:p).run(author="gemini",candidate="Draft",author_prompt="Task",validate=lambda x:x)
   self.assertFalse(o.approved);self.assertEqual(len(calls),expected);self.assertEqual(o.candidate,"")
 def test_local_validator_repair_before_peer(self):
  calls=[];g=Gate(self.runner(["Fixed",review()],calls),verify=lambda p:p)
  def val(v):
   if v!="Fixed":raise ValueError("Bad JSON")
   return v
  o=g.run(author="codex",candidate="Draft",author_prompt="Task",validate=val);self.assertTrue(o.approved);self.assertEqual([x[0] for x in calls],["codex","gemini"])
 def test_owner_flag_without_block_cannot_approve(self):
  calls=[];o=Gate(self.runner([json.dumps({"needs_owner":True,"issues":[]})],calls),verify=lambda p:p).run(author="codex",candidate="Draft",author_prompt="Task",validate=lambda x:x)
  self.assertFalse(o.approved)
 def test_lease_lost_during_review_cannot_approve(self):
  calls=[];n=[0]
  def heartbeat():
   n[0]+=1
   if n[0]>=2:raise ValueError("Lease lost")
  o=Gate(self.runner([review()],calls),verify=lambda p:p).run(author="codex",candidate="Draft",author_prompt="Task",validate=lambda x:x,heartbeat=heartbeat)
  self.assertFalse(o.approved)
 def test_no_reviewer_fails_closed(self):
  calls=[];g=Gate(self.runner([],calls),verify=lambda p:None)
  o=g.run(author="codex",candidate="Draft",author_prompt="Task",validate=lambda x:x)
  self.assertEqual(o.audit["status"],"unavailable");self.assertFalse(o.approved);self.assertEqual(calls,[])
 def test_routine_vs_formal(self):
  self.assertFalse(should_review_text("Что думаешь о паспорте?"))
  self.assertTrue(should_review_text("Напиши ТЗ на интеграцию"))
 def test_project_chat_no_commit_until_independent_pass(self):
  with tempfile.TemporaryDirectory() as raw:
   p=Path(raw);calls=[];first=json.dumps({"answer":"Draft","title":"Презентация","slides":[{"title":"Old","content":"Ошибка"}]});fixed=json.dumps({"answer":"Исправил","title":"Презентация","slides":[{"title":"New","content":"Факт проекта"}]})
   outputs=[first,review(True),fixed,review()]
   def runner(job,*a,**k):
    calls.append(job.provider)
    if job.provider=="gemini":self.assertEqual(Storyboards(p/"chat.sqlite").list("1"),[])
    return {"status":"response_ready","response":outputs.pop(0)}
   s=ProjectChat(p/"chat.sqlite",p/"queue.sqlite",runner=runner,auth=lambda x:subprocess.CompletedProcess(x,0,"Logged in using ChatGPT",""),verify=lambda p:p)
   s.submit("1","r","Создай презентацию",{"name":"Synthetic","brief":"Факт проекта"});s.drain();m=s.view("1")[0];self.assertEqual(m["quality"]["status"],"passed");self.assertEqual(m["quality"]["attempts"],2);self.assertEqual(m["artifact"]["titles"],["New"])
   self.assertEqual(calls,["codex","gemini","codex","gemini"])
 def test_project_chat_blocked_draft_not_saved(self):
  with tempfile.TemporaryDirectory() as raw:
   p=Path(raw);first=json.dumps({"answer":"Draft","title":"Draft","slides":[{"title":"Draft"}]});calls=[]
   s=ProjectChat(p/"chat.sqlite",p/"queue.sqlite",runner=self.runner([first,review(True,True)],calls),auth=lambda x:subprocess.CompletedProcess(x,0,"Logged in using ChatGPT",""),verify=lambda p:p)
   s.submit("1","r","Создай презентацию",{"name":"Synthetic"});s.drain();m=s.view("1")[0];self.assertEqual(m["quality"]["status"],"needs_owner");self.assertIsNone(m["artifact"]);self.assertEqual(Storyboards(p/"chat.sqlite").list("1"),[])
if __name__=="__main__":unittest.main()
