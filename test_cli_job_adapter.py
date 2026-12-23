import tempfile,unittest,json
from pathlib import Path
from cli_job_adapter import JobSpec,build_command,clean_env,parse_gemini,parse_codex,run_staged_job
class CLIAdapterTests(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.root=Path(self.t.name);self.work=self.root/"job";self.work.mkdir()
 def tearDown(self):self.t.cleanup()
 def test_scoped_permissions(self):
  args,cwd,allowed=build_command(JobSpec("gemini",self.work,"synthetic",("out.js",)),self.root,"agy")
  self.assertIn("--sandbox",args);self.assertNotIn("--dangerously-skip-permissions",args)
  self.assertEqual(json.loads(args[args.index("--settings")+1])["permissions"]["allow"],["write_file("+str(self.work.resolve()/"out.js")+")"])
  with self.assertRaises(ValueError):build_command(JobSpec("gemini",self.work,"synthetic",("../danger",)),self.root,"agy")
 def test_clean_env(self):
  self.assertEqual(clean_env({"PATH":"ok","OPENAI_API_KEY":"secret","GEMINI_API_KEY":"secret"}),{"PATH":"ok"})
 def test_gemini_soft_denial(self):
  r={"status":"SUCCESS","response":"", "denied_actions":[{"action":"write_file"}]}
  self.assertEqual(parse_gemini(0,json.dumps(r))["status"],"blocked")
  self.assertEqual(parse_gemini(0,json.dumps({"status":"SUCCESS","response":"OK"}))["status"],"response_ready")
 def test_codex_turn_completion_required(self):
  a=json.dumps({"type":"item.completed","item":{"type":"agent_message","text":"ok"}})
  self.assertEqual(parse_codex(0,a)["status"],"blocked")
  self.assertEqual(parse_codex(0,a+"\n"+json.dumps({"type":"turn.completed","usage":{"input_tokens":3}}))["status"],"response_ready")
 def test_requires_verified_subscription_and_denial(self):
  j=JobSpec("gemini",self.work,"test")
  assert run_staged_job(j,self.root,"agy")["reason"]=="subscription_not_verified"
  class Fake:
   returncode=0
   def communicate(self,timeout):return json.dumps({"status":"SUCCESS","response":"OK"}),"no output produced; permission auto-denied"
  def factory(*a,**kw):
   self.assertEqual(kw["cwd"],self.work.resolve());self.assertIsNotNone(kw["stdin"]);return Fake()
  self.assertEqual(run_staged_job(j,self.root,"agy",subscription_verified=True,popen=factory)["reason"],"permission_denied")
 def test_text_job_blocks_tool_attempt(self):
  j=JobSpec("codex",self.work,"test")
  args,_,_=build_command(j,self.root,"codex")
  for flag in ("shell_tool","apps","code_mode_host","code_mode","plugins","--no-subagents","--ephemeral"):
   self.assertIn(flag,args)
  events=[{"type":"item.started","item":{"type":"mcp_tool_call"}},{"type":"item.completed","item":{"type":"agent_message","text":"ok"}},{"type":"turn.completed","usage":{}}]
  class Fake:
   returncode=0
   def communicate(self,timeout):return "\n".join(map(json.dumps,events)),""
  self.assertEqual(run_staged_job(j,self.root,"codex",subscription_verified=True,popen=lambda *a,**k:Fake())["reason"],"unexpected_tool_attempt")
if __name__=="__main__":unittest.main()
