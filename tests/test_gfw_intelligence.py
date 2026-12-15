import json
import os
import unittest
from darkfleet.satellite.gfw_intelligence import (
    fetch_extended_events, fetch_4wings_dataset, search_vessels,
    fetch_vessel_insights, collect_vessel_intelligence, fetch_event_stats, GFWError,
)

class Response:
    def __init__(self, data, headers=None):
        self.data = json.dumps(data).encode()
        self.headers = headers or {}
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def read(self): return self.data

class GFWIntelligenceTests(unittest.TestCase):
    def test_extended_events_collects_fishing_port_and_longline(self):
        calls = []
        def opener(req, timeout=0):
            calls.append((req.full_url, json.loads(req.data)))
            return Response({"entries": [], "nextOffset": None, "total": 0})
        result = fetch_extended_events([1, 2, 3, 4], token="test", opener=opener)
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["record_count"], 0)
        datasets = {body["datasets"][0] for _, body in calls}
        self.assertEqual(datasets, {
            "public-global-fishing-events:latest",
            "public-global-port-visits-events:latest",
            "public-global-longline-fishing-events:latest",
            "public-global-encounters-events:latest",
        })
        self.assertTrue(all("/v3/events?" in url for url, _ in calls))
        self.assertTrue(all("limit=1000" in url for url, _ in calls))

    def test_4wings_dataset_preserves_grid_semantics(self):
        def opener(req, timeout=0):
            return Response({"entries": [{"dataset": [
                {"lat": 2.5, "lon": 1.5, "hours": 3}
            ]}]})
        result = fetch_4wings_dataset([1, 2, 3, 4],
            "public-global-presence:latest", token="test", opener=opener)
        self.assertEqual(result["record_count"], 1)
        self.assertEqual(result["records"][0]["coordinate_semantics"],
                         "aggregated_grid_cell_centre")
        self.assertEqual(result["records"][0]["source_dataset"],
                         "public-global-presence:latest")

    def test_event_stats_requests_regional_time_series(self):
        seen = {}
        def opener(req, timeout=0):
            seen["url"] = req.full_url
            seen["body"] = json.loads(req.data)
            return Response({"numEvents": 8, "numVessels": 3,
                             "timeseries": [{"date": "2026-12-01", "value": 8}]})
        result = fetch_event_stats([1, 2, 3, 4], token="test", opener=opener)
        self.assertTrue(seen["url"].endswith("/v3/events/stats"))
        self.assertEqual(seen["body"]["timeseriesInterval"], "DAY")
        self.assertIn("startDate", seen["body"])
        self.assertIn("endDate", seen["body"])
        self.assertNotIn("start-date", seen["body"])
        self.assertIn("public-global-port-visits-events:latest", seen["body"]["datasets"])
        self.assertIn("public-global-encounters-events:latest", seen["body"]["datasets"])
        self.assertEqual(result["data"]["numVessels"], 3)

    def test_4wings_vessel_presence_uses_spatial_aggregation_and_vessel_id(self):
        seen = {}
        def opener(req, timeout=0):
            seen["url"] = req.full_url
            return Response({"entries": [{"public-global-presence": [
                {"vesselId": "gfw-1", "mmsi": "211307720", "imo": "1234567",
                 "shipName": "Example Vessel", "hours": 5}
            ]}]})
        result = fetch_4wings_dataset([1, 2, 3, 4],
            "public-global-presence:latest", token="test",
            spatial_aggregation=True, group_by="VESSEL_ID",
            temporal_resolution="ENTIRE", opener=opener)
        self.assertIn("spatial-aggregation=true", seen["url"])
        self.assertIn("group-by=VESSEL_ID", seen["url"])
        self.assertNotIn("spatial-resolution", seen["url"])
        self.assertEqual(result["records"][0]["record_type"], "gfw_ais_presence_vessel")
        self.assertEqual(result["records"][0]["coordinate_semantics"],
                         "region_aggregated_vessel_presence")

    def test_vessel_search_permission_denied_stops_repeated_requests(self):
        from unittest.mock import patch
        with patch("darkfleet.satellite.gfw_intelligence.search_vessels",
                   return_value={"status": "error", "query": "1234567",
                                 "error": {"http_status": 403, "reason": "forbidden"}}) as mocked:
            result = collect_vessel_intelligence(
                [{"vessel": {"imo": "1234567"}}, {"vessel": {"mmsi": "211307720"}}],
                token="test")
        self.assertEqual(result["status"], "permission_denied")
        self.assertEqual(mocked.call_count, 1)
        self.assertEqual(result["candidate_search_count"], 1)

    def test_collector_uses_self_reported_vessel_ids_not_registry_row_ids(self):
        from unittest.mock import patch
        search_result = {
            "status": "success", "query": "1234567",
            "source_url": "https://example.test/search",
            "retrieved_at": "2026-12-15T00:00:00Z",
            "records": [{
                "dataset": "public-global-vessel-identity:latest",
                "selfReportedInfo": [{"id": "gfw-vessel-id", "ssvid": "211307720"}],
                "registryInfo": [{"id": "registry-row-id", "ssvid": "211307720"}],
            }],
        }
        captured = {}
        def fake_details(vessels, **kwargs):
            captured["details"] = vessels
            return {"status": "success", "records": [], "record_count": 0}
        def fake_insights(vessels, **kwargs):
            captured["insights"] = vessels
            return {"status": "success", "records": [], "record_count": 0}
        with patch("darkfleet.satellite.gfw_intelligence.search_vessels",
                   return_value=search_result):
            with patch("darkfleet.satellite.gfw_intelligence.fetch_vessels_by_ids",
                       side_effect=fake_details):
                with patch("darkfleet.satellite.gfw_intelligence.fetch_vessel_insights",
                           side_effect=fake_insights):
                    result = collect_vessel_intelligence(
                        [{"vessel": {"imo": "1234567"}}], token="test")
        expected = [{"datasetId": "public-global-vessel-identity:latest",
                     "vesselId": "gfw-vessel-id"}]
        self.assertEqual(captured["details"], expected)
        self.assertEqual(captured["insights"], expected)
        self.assertEqual(result["unique_gfw_vessel_ids"], 1)

    def test_ais_presence_identity_links_by_exact_mmsi(self):
        from darkfleet.satellite.gfw_intelligence import link_gfw_ais_presence_candidates
        report = {"flagged_vessels": [{"mmsi": "211307720", "imo": "1234567",
                                       "name": "Example Vessel"}]}
        rows = [
            {"vesselId": "gfw-presence-1", "mmsi": "211307720", "imo": "1234567",
             "shipName": "Example Vessel", "hours": 4, "entryTimestamp": "2026-12-02T00:00:00Z",
             "exitTimestamp": "2026-12-02T04:00:00Z", "firstTransmissionDate": "2010-01-01",
             "lastTransmissionDate": "2026-12-02T04:00:00Z"},
            {"vesselId": "gfw-presence-1", "mmsi": "211307720", "imo": "1234567",
             "shipName": "Example Vessel", "hours": 3, "entryTimestamp": "2026-12-01T00:00:00Z",
             "exitTimestamp": "2026-12-01T03:00:00Z", "firstTransmissionDate": "2009-01-01",
             "lastTransmissionDate": "2026-12-01T03:00:00Z"},
        ]
        result = link_gfw_ais_presence_candidates(report, rows)
        link = result["flagged_vessels"][0]["gfw_ais_presence"]
        self.assertEqual(link["status"], "unique_exact_identifier_candidate")
        self.assertEqual(link["presence_hours"], 7)
        self.assertEqual(link["entry_timestamp"], "2026-12-01T00:00:00Z")
        self.assertEqual(link["first_transmission"], "2009-01-01")
        self.assertEqual(link["exit_timestamp"], "2026-12-02T04:00:00Z")
        self.assertTrue(link["human_review_required"])

    def test_vessel_search_requests_registry_ownership_and_authorizations(self):
        seen = {}
        def opener(req, timeout=0):
            seen["url"] = req.full_url
            return Response({"entries": [{"dataset": "public-global-vessel-identity:latest"}],
                             "total": 1, "since": "cursor"})
        result = search_vessels("1234567", token="test", opener=opener)
        self.assertEqual(result["record_count"], 1)
        self.assertIn("datasets%5B0%5D=public-global-vessel-identity%3Alatest", seen["url"])
        self.assertIn("OWNERSHIP", seen["url"])
        self.assertIn("AUTHORIZATIONS", seen["url"])
        self.assertIn("includes%5B0%5D=MATCH_CRITERIA", seen["url"])
        self.assertIn("includes%5B1%5D=OWNERSHIP", seen["url"])
        self.assertIn("MATCH_CRITERIA", seen["url"])

    def test_insights_uses_documented_post_json_contract(self):
        from unittest.mock import patch
        seen = {}
        def opener(req, timeout=0):
            seen["url"] = req.full_url
            seen["method"] = req.get_method()
            seen["headers"] = dict(req.header_items())
            seen["body"] = json.loads(req.data.decode("utf-8"))
            return Response({"apparentFishing": {"vesselId": "v-1"},
                             "vesselIdentity": {"vesselId": "v-1"}})
        with patch.dict(os.environ, {"GFW_ENABLE_RESTRICTED_INSIGHTS": "true"}):
            result = fetch_vessel_insights(
                [{"datasetId": "public-global-vessel-identity:latest", "vesselId": "v-1"}],
                token="test", start_date="2026-01-01", end_date="2026-12-01",
                opener=opener)
        self.assertEqual(seen["url"], "https://gateway.api.globalfishingwatch.org/v3/insights/vessels")
        self.assertEqual(seen["method"], "POST")
        self.assertEqual(seen["headers"]["Content-type"], "application/json")
        self.assertEqual(seen["headers"]["Authorization"], "Bearer test")
        self.assertEqual(seen["body"]["vessels"], [{
            "datasetId": "public-global-vessel-identity:latest", "vesselId": "v-1"
        }])
        self.assertIn("FISHING", seen["body"]["includes"])
        self.assertIn("VESSEL-IDENTITY-FLAG-CHANGES", seen["body"]["includes"])
        self.assertEqual(seen["body"]["startDate"], "2026-01-01")
        self.assertEqual(seen["body"]["endDate"], "2026-12-01")
        self.assertEqual(result["query"]["request_method"], "POST")
        self.assertEqual(result["record_count"], 1)

    def test_insights_retries_only_after_provider_names_denied_includes(self):
        from unittest.mock import patch
        seen = []
        def opener(req, timeout=0):
            body = json.loads(req.data.decode("utf-8"))
            seen.append(body["includes"])
            if len(seen) == 1:
                raise GFWError("GFW request failed", status=403,
                    reason='{"messages":[{"detail":"You do not have permissions to request the [VESSEL-IDENTITY-FLAG-CHANGES, VESSEL-IDENTITY-MOU-LIST] insights"}]}')
            return Response({"fishing": [{"vesselId": "v-1"}]})
        with patch.dict(os.environ, {"GFW_ENABLE_RESTRICTED_INSIGHTS": "true"}):
            result = fetch_vessel_insights(
                [{"datasetId": "public-global-vessel-identity:latest", "vesselId": "v-1"}],
                token="test", opener=opener)
        self.assertEqual(len(seen), 2)
        self.assertIn("FISHING", seen[1])
        self.assertNotIn("VESSEL-IDENTITY-FLAG-CHANGES", seen[1])
        self.assertNotIn("VESSEL-IDENTITY-MOU-LIST", seen[1])
        self.assertEqual(result["status"], "partial_permissions")
        self.assertEqual(result["query"]["denied_includes"], [
            "VESSEL-IDENTITY-FLAG-CHANGES", "VESSEL-IDENTITY-MOU-LIST"])
        self.assertEqual(result["record_count"], 1)

    def test_insights_defaults_to_valid_seven_day_date_range(self):
        seen = {}
        def opener(req, timeout=0):
            seen["body"] = json.loads(req.data.decode("utf-8"))
            return Response({"vesselIdentity": {"vesselId": "v-1"}})
        result = fetch_vessel_insights(
            [{"datasetId": "public-global-vessel-identity:latest", "vesselId": "v-1"}],
            token="test", opener=opener)
        from datetime import date
        start = date.fromisoformat(seen["body"]["startDate"])
        end = date.fromisoformat(seen["body"]["endDate"])
        self.assertEqual((end - start).days, 6)
        self.assertEqual(result["status"], "partial_configured_scope")
        self.assertEqual(result["query"]["not_requested_includes"], [
            "VESSEL-IDENTITY-FLAG-CHANGES", "VESSEL-IDENTITY-MOU-LIST"])
        self.assertNotIn("VESSEL-IDENTITY-FLAG-CHANGES", seen["body"]["includes"])

    def test_insights_rejects_invalid_date_range_before_request(self):
        called = []
        def opener(req, timeout=0):
            called.append(req.full_url)
            return Response({})
        with self.assertRaises(ValueError):
            fetch_vessel_insights(
                [{"datasetId": "public-global-vessel-identity:latest", "vesselId": "v-1"}],
                token="test", start_date="2019-12-31", end_date="2020-01-02",
                opener=opener)
        self.assertEqual(called, [])

    def test_collection_keeps_search_hits_as_candidates_and_calls_insights(self):
        calls = {"count": 0}
        seen_search_datasets = []
        insights_request = {}
        def opener(req, timeout=0):
            calls["count"] += 1
            if "/insights/vessels" in req.full_url:
                insights_request["url"] = req.full_url
                insights_request["method"] = req.get_method()
                insights_request["body"] = json.loads(req.data.decode("utf-8"))
            if "/vessels/search" in req.full_url:
                seen_search_datasets.append("latest" if "public-global-vessel-identity%3Alatest" in req.full_url else "unexpected")
                dataset = "public-global-vessel-identity:latest"
                return Response({"entries": [{
                    "dataset": dataset,
                    "selfReportedInfo": [{"id": "gfw-id-1", "imo": "1234567"}],
                    "registryInfo": [{"id": "gfw-id-1", "imo": "1234567"}],
                    "registryOwners": [{"name": "Example Owner"}],
                }]})
            return Response({"entries": [{"vesselId": "gfw-id-1"}]})
        result = collect_vessel_intelligence(
            [{"record_type": "ais_gap", "vessel": {"imo": "1234567"}}],
            token="test", opener=opener)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["insights"]["status"], "partial_configured_scope")
        self.assertEqual(result["unique_gfw_vessel_ids"], 1)
        self.assertEqual(len(result["vessel_records"]), 1)
        self.assertEqual(calls["count"], 3)
        self.assertIn("latest", seen_search_datasets)
        self.assertNotIn("unexpected", seen_search_datasets)
        self.assertEqual(result["insight_candidate_count"], 1)
        self.assertEqual(insights_request["url"],
                         "https://gateway.api.globalfishingwatch.org/v3/insights/vessels")
        self.assertEqual(insights_request["method"], "POST")
        self.assertEqual(insights_request["body"]["vessels"], [{
            "datasetId": "public-global-vessel-identity:latest", "vesselId": "gfw-id-1"
        }])
        self.assertIn("candidate", result["notice"])

    def test_collection_reports_partial_when_some_insight_permissions_are_denied(self):
        from unittest.mock import patch
        search_result = {"status": "success", "query": "1234567",
            "records": [{"dataset": "public-global-vessel-identity:latest",
                         "selfReportedInfo": [{"id": "gfw-id-1", "imo": "1234567"}],
                         "registryInfo": [{"id": "gfw-id-1", "imo": "1234567"}]}]}
        partial_insights = {"status": "partial_permissions", "records": [{"fishing": []}],
            "record_count": 1, "query": {"denied_includes": ["VESSEL-IDENTITY-MOU-LIST"]}}
        with patch("darkfleet.satellite.gfw_intelligence.search_vessels", return_value=search_result), \
             patch("darkfleet.satellite.gfw_intelligence.fetch_vessels_by_ids",
                   return_value={"status": "success", "records": [], "record_count": 0}), \
             patch("darkfleet.satellite.gfw_intelligence.fetch_vessel_insights",
                   return_value=partial_insights):
            result = collect_vessel_intelligence(
                [{"vessel": {"imo": "1234567"}}], token="test")
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["insights"]["status"], "partial_permissions")
        self.assertEqual(result["errors"][0]["denied_includes"], ["VESSEL-IDENTITY-MOU-LIST"])

    def test_full_vessel_details_include_registry_history(self):
        seen = {}
        def opener(req, timeout=0):
            seen["url"] = req.full_url
            return Response({"entries": [{"registryInfo": [{"imo": "1234567"}],
                                          "registryOwners": [{"name": "Owner"}]}]})
        from darkfleet.satellite.gfw_intelligence import fetch_vessels_by_ids
        result = fetch_vessels_by_ids(
            [{"datasetId": "public-global-vessel-identity:latest", "vesselId": "v-1"}],
            token="test", opener=opener)
        self.assertIn("registries-info-data=ALL", seen["url"])
        self.assertIn("includes%5B0%5D=POTENTIAL_RELATED_SELF_REPORTED_INFO", seen["url"])
        self.assertEqual(result["records"][0]["registryOwners"][0]["name"], "Owner")

    def test_registry_candidate_links_only_on_exact_identifiers(self):
        from darkfleet.satellite.gfw_intelligence import link_gfw_registry_candidates
        report = {"flagged_vessels": [{"imo": "1234567", "mmsi": "211307720",
                                       "name": "Example Vessel"}]}
        intel = {"vessel_records": [{
            "source_url": "https://example.test/gfw",
            "raw_entry": {
                "dataset": "public-global-vessel-identity:latest",
                "selfReportedInfo": [{"id": "gfw-id", "imo": "1234567",
                                      "ssvid": "211307720", "shipname": "Example Vessel"}],
                "registryInfo": [{"id": "gfw-id", "imo": "1234567",
                                  "ssvid": "211307720", "shipname": "Example Vessel"}],
                "registryOwners": [{"name": "Example Owner"}],
                "registryPublicAuthorizations": [{"sourceCode": "REGISTRY"}]
            }
        }]}
        result = link_gfw_registry_candidates(report, intel)
        link = result["flagged_vessels"][0]["gfw_registry_link"]
        self.assertEqual(link["status"], "unique_exact_identifier_candidate")
        self.assertIn("exact_imo", link["match_basis"])
        self.assertTrue(link["human_review_required"])
        self.assertEqual(link["registry_owners"][0]["name"], "Example Owner")

    def test_registry_name_only_is_not_an_exact_identity_link(self):
        from darkfleet.satellite.gfw_intelligence import link_gfw_registry_candidates
        report = {"flagged_vessels": [{"name": "Example Vessel"}]}
        intel = {"vessel_records": [{
            "raw_entry": {"selfReportedInfo": [{"id": "gfw-id", "shipname": "Example Vessel"}]}
        }]}
        result = link_gfw_registry_candidates(report, intel)
        self.assertEqual(result["flagged_vessels"][0]["gfw_registry_link"]["status"],
                         "name_only_candidate")

    def test_missing_credentials_are_explicit(self):
        self.assertEqual(fetch_extended_events([1,2,3,4], token="")["status"],
                         "skipped_missing_credentials")
        self.assertEqual(search_vessels("1234567", token="")["status"],
                         "skipped_missing_credentials")

if __name__ == "__main__":
    unittest.main()
