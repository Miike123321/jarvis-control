import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch,MagicMock
import source_read_oauth as src
class SourceReadTests(unittest.TestCase):
 def test_separate_scopes_and_ambient_not_used(self):
  with tempfile.TemporaryDirectory() as d:
   self.assertEqual(src.status(d,"sheets"),"not_connected")
   p=src.credential_path(d,"sheets");p.parent.mkdir(parents=True);p.parent.chmod(0o700);p.parent.parent.chmod(0o700)
   p.write_text(json.dumps({"type":"authorized_user","refresh_token":"test","scopes":[src.SCOPES["sheets"]]}));p.chmod(0o600)
   self.assertEqual(src.status(d,"sheets"),"configured_unverified");self.assertEqual(src.status(d,"docs"),"not_connected")
   p.write_text(json.dumps({"type":"authorized_user","refresh_token":"test","scopes":[src.SCOPES["sheets"],"https://www.googleapis.com/auth/drive"]}))
   self.assertEqual(src.status(d,"sheets"),"blocked")
   p.chmod(0o644);self.assertEqual(src.status(d,"sheets"),"blocked")
 def test_registry_calls_only_exact_google_endpoint(self):
  s=MagicMock();s.__enter__.return_value=s;s.get.return_value.json.return_value={"sheets":[{"data":[{"rowData":[1]}]}]}
  with patch.object(src,"session",return_value=s):
   self.assertEqual(src.fetch_register("/tmp","abcdefghijk"),[1])
   s.get.assert_called_once();self.assertEqual(s.get.call_args.args[0],"https://sheets.googleapis.com/v4/spreadsheets/abcdefghijk");self.assertEqual(s.get.call_args.kwargs["params"]["fields"],"sheets(data(rowData(values(formattedValue,hyperlink,userEnteredValue))))")
   with self.assertRaises(ValueError):src.fetch_register("/tmp","https://evil.invalid")
 def test_passport_is_restricted_to_cached_project(self):
  with self.assertRaises(ValueError):src.fetch_passport("/tmp",{"projects":[]},"1")
  for bad in ("https://docs.google.com.evil.invalid/document/d/abcdefghijk/edit","https://docs.google.com@evil.invalid/document/d/abcdefghijk/edit","https://docs.google.com/spreadsheets/d/abcdefghijk/edit"):
   with self.assertRaises(ValueError):src.passport_id(bad)
  self.assertEqual(src.passport_id("https://docs.google.com/document/d/abcdefghijk/edit#heading=x"),"abcdefghijk")
 def test_docs_reader_exact_id_text_only(self):
  h=MagicMock();s=MagicMock();s.__enter__.return_value=s;s.get.return_value.__enter__.return_value=h
  h.iter_content.return_value=[json.dumps({"documentId":"abcdefghijk","tabs":[{"documentTab":{"body":{"content":[{"paragraph":{"elements":[{"textRun":{"content":"Sample"}}]}}]}}}]}).encode()]
  with patch.object(src,"session",return_value=s) as ss:
   data=src.fetch_passport("/tmp",{"projects":[{"id":"1","passport":"https://docs.google.com/document/d/abcdefghijk/edit"}]},"1")
   self.assertEqual(data["text"],"Sample");ss.assert_called_once_with("/tmp","docs")
   self.assertEqual(s.get.call_args.args[0],"https://docs.googleapis.com/v1/documents/abcdefghijk");self.assertEqual(s.get.call_args.kwargs["params"]["fields"],"documentId,tabs")
if __name__=="__main__":unittest.main()
