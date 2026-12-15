import os
import tempfile
import unittest
from datetime import date, timedelta


DB_FILE = os.path.join(tempfile.gettempdir(), "toulian-api-test.db")
os.environ["DATABASE_URL"] = f"sqlite:///{DB_FILE}"
os.environ["AUTO_CREATE_TABLES"] = "1"
os.environ["ALLOW_TEST_AUTH"] = "1"

from wxcloudrun import app, db  # noqa: E402


class ApiTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config.update(TESTING=True)

    def setUp(self):
        with app.app_context():
            db.drop_all()
            db.create_all()
        self.client = app.test_client()

    @staticmethod
    def headers(openid):
        return {
            "X-Test-OpenID": openid,
            "Content-Type": "application/json",
        }

    def create_user(self, openid, handle, nickname, goal="habit", sex="female"):
        response = self.client.put(
            "/api/me",
            headers=self.headers(openid),
            json={
                "toulianId": handle,
                "nickname": nickname,
                "goal": goal,
                "sex": sex,
                "age": 28,
                "height": 165,
                "weight": 58,
                "daysPerWeek": 3,
            },
        )
        self.assertEqual(response.status_code, 200, response.get_json())
        return response.get_json()["data"]["user"]

    def test_health_and_profile(self):
        response = self.client.get("/api/health", headers=self.headers("health_user"))
        self.assertEqual(response.status_code, 200)
        data = response.get_json()["data"]
        self.assertEqual(data["database"], "ok")
        self.assertTrue(data["identityHeaderPresent"])
        self.assertEqual(data["version"], "1.1.5")

        first = self.client.get("/api/me", headers=self.headers("user_one"))
        self.assertTrue(first.get_json()["data"]["needsSetup"])
        user = self.create_user("user_one", "toulian_01", "阿偷", "muscle")
        self.assertEqual(user["toulianId"], "toulian_01")
        self.assertEqual(user["profile"]["goal"], "muscle")
        changed_handle = self.client.put(
            "/api/me",
            headers=self.headers("user_one"),
            json={"toulianId": "toulian_02", "nickname": "阿偷"},
        )
        self.assertEqual(changed_handle.status_code, 409)
        changed_case = self.client.put(
            "/api/me",
            headers=self.headers("user_one"),
            json={"toulianId": "TOULIAN_01", "nickname": "阿偷"},
        )
        self.assertEqual(changed_case.status_code, 409)
        invalid_handle = self.client.put(
            "/api/me",
            headers=self.headers("user_long"),
            json={"toulianId": "123456789012345678901", "nickname": "过长"},
        )
        self.assertEqual(invalid_handle.status_code, 400)

        self.create_user("user_two", "runner_02", "小跑")
        duplicate = self.client.put(
            "/api/me",
            headers=self.headers("user_three"),
            json={"toulianId": "TOULIAN_01", "nickname": "重复"},
        )
        self.assertEqual(duplicate.status_code, 409)

    def test_friend_request_and_private_training_summary(self):
        self.create_user("user_one", "toulian_01", "阿偷")
        self.create_user("user_two", "runner_02", "小跑")
        self.create_user("user_three", "walker_03", "小走")

        friend_request = self.client.post(
            "/api/friend-requests",
            headers=self.headers("user_one"),
            json={"toulianId": "runner_02"},
        )
        self.assertEqual(friend_request.status_code, 201)

        requests = self.client.get(
            "/api/friend-requests", headers=self.headers("user_two")
        ).get_json()["data"]["incoming"]
        self.assertEqual(len(requests), 1)
        request_id = requests[0]["id"]
        accepted = self.client.post(
            f"/api/friend-requests/{request_id}/accept",
            headers=self.headers("user_two"),
        )
        self.assertEqual(accepted.status_code, 200)

        third_request = self.client.post(
            "/api/friend-requests",
            headers=self.headers("user_three"),
            json={"toulianId": "runner_02"},
        )
        self.assertEqual(third_request.status_code, 201)
        third_requests = self.client.get(
            "/api/friend-requests", headers=self.headers("user_two")
        ).get_json()["data"]["incoming"]
        third_request_id = next(
            item["id"] for item in third_requests
            if item["user"]["toulianId"] == "walker_03"
        )
        self.client.post(
            f"/api/friend-requests/{third_request_id}/accept",
            headers=self.headers("user_two"),
        )

        today = date.today()
        yesterday = today - timedelta(days=1)
        before_yesterday = today - timedelta(days=2)
        records = {
            today.isoformat(): {
                "training": [{"minutes": 30}],
                "meals": [{"name": "米饭", "kcal": 200}],
                "period": {"active": True},
            },
            yesterday.isoformat(): {
                "training": [{"minutes": 20}],
                "water": {"totalMl": 800},
            },
            before_yesterday.isoformat(): {
                "sleep": {"durationMinutes": 460},
                "customLogs": [{"name": "维生素 D", "value": 1}],
                "rest": {"active": True},
            },
        }
        saved = self.client.put(
            "/api/records",
            headers=self.headers("user_one"),
            json={"records": records},
        )
        self.assertEqual(saved.status_code, 200, saved.get_json())
        self.client.put(
            "/api/records",
            headers=self.headers("user_three"),
            json={"records": {
                today.isoformat(): {
                    "training": [{"minutes": 10}],
                    "sleep": {"durationMinutes": 420},
                }
            }},
        )

        friends = self.client.get(
            "/api/friends", headers=self.headers("user_two")
        ).get_json()["data"]["friends"]
        self.assertEqual(len(friends), 2)
        friend = next(item for item in friends if item["nickname"] == "阿偷")
        summary = friend["trainingSummary"]
        week_start = today - timedelta(days=today.weekday())
        expected_week_days = 1 + (1 if yesterday >= week_start else 0)
        expected_week_minutes = 30 + (20 if yesterday >= week_start else 0)
        self.assertEqual(summary["weeklyTrainingDays"], expected_week_days)
        self.assertEqual(summary["weeklyTrainingMinutes"], expected_week_minutes)
        self.assertEqual(summary["currentStreak"], 3)
        self.assertNotIn("period", summary)
        self.assertNotIn("meals", summary)
        walker = next(item for item in friends if item["nickname"] == "小走")
        self.assertEqual(walker["trainingSummary"]["weeklyTrainingDays"], 1)
        self.assertEqual(walker["trainingSummary"]["weeklyTrainingMinutes"], 10)
        self.assertEqual(walker["trainingSummary"]["currentStreak"], 1)

        overview = self.client.get(
            "/api/friends/overview", headers=self.headers("user_two")
        )
        self.assertEqual(overview.status_code, 200, overview.get_json())
        overview_data = overview.get_json()["data"]
        self.assertFalse(overview_data["needsSetup"])
        self.assertEqual(overview_data["user"]["toulianId"], "runner_02")
        self.assertEqual(len(overview_data["friends"]), 2)
        self.assertIn("incoming", overview_data)
        self.assertIn("outgoing", overview_data)

    def test_sync_and_import_bundle(self):
        self.create_user("user_one", "toulian_01", "阿偷")
        today = date.today().isoformat()
        payload = {
            "records": {
                today: {
                    "water": {"totalMl": 300, "entries": []},
                }
            },
            "customFoods": [
                {"name": "自制八宝粥", "kcal": 120, "protein": 3, "carbs": 24, "fat": 2}
            ],
            "recentFoods": ["rice"],
            "customStrengthExercises": [{"name": "自选动作", "bodyPartId": "other"}],
            "customBodyParts": [{"name": "小腿后侧"}],
            "customTrackers": [
                {
                    "id": "tracker_vitamin_d",
                    "name": "维生素 D",
                    "type": "count",
                    "unit": "粒",
                    "defaultValue": 1,
                    "targetValue": 1,
                    "logMode": "target",
                    "colorKey": "orange",
                    "homeVisible": True,
                    "sortOrder": 1797052002718,
                    "status": "active",
                }
            ],
        }
        imported = self.client.post(
            "/api/import",
            headers=self.headers("user_one"),
            json=payload,
        )
        self.assertEqual(imported.status_code, 200, imported.get_json())
        sync = self.client.get("/api/sync", headers=self.headers("user_one"))
        data = sync.get_json()["data"]
        self.assertIn(today, data["records"])
        self.assertEqual(data["records"][today]["water"]["totalMl"], 300)
        self.assertEqual(len(data["customFoods"]), 1)
        self.assertEqual(len(data["customTrackers"]), 1)
        self.assertEqual(data["customTrackers"][0]["name"], "维生素 D")
        self.assertEqual(data["customTrackers"][0]["colorKey"], "orange")
        self.assertEqual(data["customTrackers"][0]["sortOrder"], 1000000)

    def test_delete_account(self):
        self.create_user("user_one", "toulian_01", "阿偷")
        deleted = self.client.delete("/api/me", headers=self.headers("user_one"))
        self.assertEqual(deleted.status_code, 200)
        self.assertTrue(deleted.get_json()["data"]["deleted"])
        restored = self.client.get("/api/me", headers=self.headers("user_one"))
        self.assertEqual(restored.status_code, 200)
        self.assertTrue(restored.get_json()["data"]["needsSetup"])


if __name__ == "__main__":
    unittest.main()
