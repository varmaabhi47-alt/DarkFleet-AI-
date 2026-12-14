import io, json, unittest, urllib.error
from datetime import datetime, timezone
from darkfleet.satellite.gfw import fetch_sar_unmatched, fetch_events, _bbox

class Response:
    def __init__(self,data,headers=None): self.data=json.dumps(data).encode(); self.headers=headers or {}
    def __enter__(self): return self
    def __exit__(self,*args): return False
    def read(self): return self.data

class GFWTests(unittest.TestCase):
    def test_bbox_validation(self):
        with self.assertRaises(ValueError): _bbox("1,2,3")
        with self.assertRaises(ValueError): _bbox("181,0,182,1")

    def test_missing_token_is_explicit(self):
        result=fetch_sar_unmatched([1,2,3,4],token="")
        self.assertEqual(result["status"],"skipped_missing_credentials")
        self.assertEqual(result["records"],[])

    def test_sar_report_preserves_grid_semantics_and_provenance(self):
        seen={}
        def opener(req,timeout=0):
            seen["url"]=req.full_url
            seen["body"]=json.loads(req.data)
            return Response({"entries":[{"public-global-sar-presence:latest":[
                {"date":"2026-12-01 10:00","detections":3,"lat":24.5,"lon":56.5}]}]}, headers={"x-ratelimit-daily-remaining-requests":"49990"})
        result=fetch_sar_unmatched([55,23,58,27],days=3,token="secret",
            now=datetime(2026,12,14,tzinfo=timezone.utc),opener=opener)
        row=result["records"][0]
        self.assertEqual(result["status"],"success")
        self.assertEqual(row["coordinate_semantics"],"aggregated_grid_cell_centre")
        self.assertEqual(row["detections"],3)
        self.assertIn("source_url",row);self.assertIn("retrieved_at",row)
        self.assertEqual(result["rate_limit"]["x-ratelimit-daily-remaining-requests"],49990)
        self.assertEqual(seen["body"]["geojson"]["type"],"Polygon")
        self.assertEqual(len(seen["body"]["geojson"]["coordinates"][0]),5)
        self.assertIn("matched",seen["url"])

    def test_events_uses_bounded_pagination_and_both_event_types(self):
        calls=[]
        def opener(req,timeout=0):
            calls.append((req.full_url,json.loads(req.data)))
            return Response({"entries":[],"nextOffset":None,"total":0})
        result=fetch_events([1,2,3,4],days=2,token="secret",opener=opener)
        self.assertEqual(result["status"],"success")
        self.assertEqual(len(calls),3)
        self.assertTrue(all("/v3/events?" in call[0] and "/api/v3/events" not in call[0] for call in calls))
        self.assertTrue(all(call[1]["startDate"] and call[1]["endDate"] for call in calls))
        datasets={x[1]["datasets"][0] for x in calls}
        self.assertEqual(len(datasets),3)
        self.assertTrue(all("geometry" in x[1] for x in calls))
        gap_call=next(x for x in calls if x[1]["datasets"][0]=="public-global-gaps-events:latest")
        self.assertEqual(set(gap_call[1]["types"]),{"GAP_START","GAP"})


    def test_http_auth_error_is_transparent(self):
        def opener(req,timeout=0):
            raise urllib.error.HTTPError(req.full_url,401,"Unauthorized",{},io.BytesIO(b"invalid token"))
        result=fetch_sar_unmatched([1,2,3,4],token="bad-token",opener=opener)
        self.assertEqual(result["status"],"error")
        self.assertEqual(result["error"]["http_status"],401)
        self.assertIn("invalid token",result["error"]["reason"])


    def test_events_marks_pagination_truncation(self):
        def opener(req,timeout=0):
            return Response({"entries":[{"id":"event"}],"nextOffset":100,"total":1000})
        result=fetch_events([1,2,3,4],days=2,token="secret",page_size=100,max_pages=1,opener=opener)
        self.assertEqual(result["status"],"partial")
        self.assertTrue(all(page.get("truncated") for page in result["pages"]))
        self.assertTrue(all(page.get("remaining_estimate")==900 for page in result["pages"]))

    def test_events_follows_next_offset_across_multiple_pages(self):
        calls=[]
        def opener(req,timeout=0):
            from urllib.parse import parse_qs, urlparse
            offset=int(parse_qs(urlparse(req.full_url).query)["offset"][0])
            calls.append(offset)
            if offset==0:
                return Response({"entries":[{"id":"first"}],"nextOffset":1,"total":2})
            return Response({"entries":[{"id":"second"}],"nextOffset":None,"total":2})
        result=fetch_events([1,2,3,4],days=2,token="secret",page_size=1,max_pages=2,opener=opener)
        self.assertEqual(result["status"],"success")
        self.assertEqual(result["record_count"],6)
        self.assertEqual(calls,[0,1,0,1,0,1])
        self.assertTrue(all(len([p for p in result["pages"] if p["type"]==kind])==2
                            for kind in ("encounter","loitering","ais_gap")))


    def test_429_uses_bounded_exponential_backoff(self):
        from unittest.mock import patch
        attempts={"count":0}
        def opener(req,timeout=0):
            attempts["count"]+=1
            raise urllib.error.HTTPError(req.full_url,429,"Too Many Requests",{},io.BytesIO(b"rate limited"))
        with patch("darkfleet.satellite.gfw.time.sleep") as sleep:
            result=fetch_sar_unmatched([1,2,3,4],token="test-token",opener=opener)
        self.assertEqual(attempts["count"],3)
        self.assertEqual(sleep.call_count,2)
        self.assertEqual(result["status"],"error")
        self.assertEqual(result["error"]["http_status"],429)

if __name__=="__main__": unittest.main()
