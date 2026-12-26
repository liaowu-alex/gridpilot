"""Side-by-side review through authenticated HTTP and disposable SQLite."""

import unittest
from base64 import b64decode

from app import store

if __package__:
    from . import test_media as fixtures
else:
    import test_media as fixtures


# Valid 1x1 black and white PNGs of equal length. Filename and size cannot
# distinguish the sources, and no input digest is supplied by the task.
BLACK = b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAAAAAA6fptVAAAACklEQVR4nGNgAAAA"
    "AgABSK+kcQAAAABJRU5ErkJggg=="
)
WHITE = b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAAAAAA6fptVAAAACklEQVR4nGP4DwAB"
    "AQEAsTj2FAAAAABJRU5ErkJggg=="
)
KEY = "svd-xt-7fps"


class MediaComparisonTest(unittest.TestCase):
    start = fixtures.MediaTest.start
    state = fixtures.MediaTest.state
    post = fixtures.MediaTest.post
    act = fixtures.MediaTest.act
    live = fixtures.MediaTest.live
    worker = fixtures.MediaTest.worker
    node = fixtures.MediaTest.node
    ready = fixtures.MediaTest.ready
    member = fixtures.MediaTest.member
    claim = fixtures.MediaTest.claim
    report = fixtures.MediaTest.report
    upload = fixtures.MediaTest.upload

    def setUp(self):
        fixtures.MediaTest.setUp(self)
        self.ready()
        self.publish()

    def publish(self, key=KEY, base=0):
        self.act(
            "quality.publish",
            {"key": key, "name": "短片复核", "manual": "对比气球运动", "base": base},
        )

    def group(self, *keys):
        children = [{"name": f"短片 {i}", "key": k} for i, k in enumerate(keys)]
        group = self.act("task.create", {"name": "运动对比", "children": children})
        return group["child_ids"]

    def complete(self, task, source=BLACK, name="input.png", *, output=True):
        self.claim(task)
        self.report(task, output={"files": [task + ".mp4"]})
        row = self.state()["evaluations"][0]
        self.assertEqual(row["task"], task)
        self.assertEqual(self.upload(row, data=source, name=name).status_code, 200)
        if output:
            self.video(row)
        return row

    def video(self, row):
        res = self.upload(
            row, "output", fixtures.MP4, row["task"] + ".mp4", "video/mp4"
        )
        self.assertEqual(res.status_code, 200)

    def read(self, row, client=None):
        res = (client or self.client).get(fixtures.url(row))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(set(res.json["result"]), {"input", "output"})
        return res.json

    def test_symmetric_pair_and_independent_decisions(self):
        first, second = self.group(KEY, KEY)
        a = self.complete(first)
        b = self.complete(second, name="renamed.png", output=False)
        self.assertIsNone(self.read(a)["comparison"])
        self.assertIsNone(self.read(b)["comparison"])
        self.video(b)
        tester = self.member("tester")
        for row, other in ((a, b), (b, a)):
            response = self.read(row, tester)
            peer_output = self.read(other, tester)["result"]["output"]
            self.assertEqual(
                response["comparison"], {"id": other["id"], "output": peer_output}
            )
            self.assertEqual(peer_output["url"], fixtures.url(other) + "/output")
            res = tester.get(peer_output["url"], headers={"Range": "bytes=0-15"})
            self.assertEqual(res.status_code, 206)
            self.assertEqual(res.data, fixtures.MP4[:16])

        self.act(
            "quality.review",
            {"id": a["id"], "passed": True, "note": "运动自然"},
            client=tester,
        )
        decisions = {r["id"]: r["decision"] for r in self.state()["evaluations"]}
        self.assertEqual(decisions, {a["id"]: "pass", b["id"]: "review"})
        self.assertEqual(self.read(b, tester)["comparison"]["id"], a["id"])
        self.assertEqual(self.read(a, tester)["comparison"]["id"], b["id"])

    def test_comparison_respects_quality_read_including_direct_playback(self):
        a, b = [self.complete(task) for task in self.group(KEY, KEY)]
        viewer = self.member("viewer")
        peer = self.read(a, viewer)["comparison"]
        self.assertEqual(peer["id"], b["id"])
        for client, code in [(self.app.test_client(), 401), (self.member("ops"), 403)]:
            for path in (fixtures.url(a), peer["output"]["url"]):
                res = client.get(path)
                self.assertEqual(res.status_code, code)
                self.assertNotIn(b["id"], res.get_data(as_text=True))

    def test_same_name_and_size_are_insufficient_and_other_groups_are_ignored(self):
        first, second = self.group(KEY, KEY)
        a = self.complete(first)
        b = self.complete(second, WHITE)
        (third,) = self.group(KEY)
        c = self.complete(third)
        for row in (a, b, c):
            self.assertIsNone(self.read(row)["comparison"])

    def test_ungrouped_tasks_do_not_share_a_parent(self):
        rows = []
        for name in ("A", "B"):
            task = self.act("task.create", {"name": name, "key": KEY})
            rows.append(self.complete(task["id"]))
        for row in rows:
            self.assertIsNone(self.read(row)["comparison"])

    def test_multiple_matching_peers_are_ambiguous(self):
        rows = [self.complete(task) for task in self.group(KEY, KEY, KEY)]
        for row in rows:
            self.assertIsNone(self.read(row)["comparison"])

    def test_one_matching_peer_among_different_inputs(self):
        first, second, third = self.group(KEY, KEY, KEY)
        a = self.complete(first)
        b = self.complete(second, WHITE)
        c = self.complete(third)
        self.assertEqual(self.read(a)["comparison"]["id"], c["id"])
        self.assertIsNone(self.read(b)["comparison"])
        self.assertEqual(self.read(c)["comparison"]["id"], a["id"])

    def test_archived_attempt_is_neither_anchor_nor_peer(self):
        a, b = [self.complete(task) for task in self.group(KEY, KEY)]
        self.assertEqual(self.read(a)["comparison"]["id"], b["id"])
        # Model a restored snapshot with an old successful run still attached.
        # The normal queue only allows failed or cancelled tasks to retry.
        with self.app.app_context(), store.transaction() as (_, state):
            task = next(t for t in state["tasks"] if t["id"] == b["task"])
            task["attempt"] += 1
        for row in (a, b):
            result = self.read(row)
            self.assertIsNone(result["comparison"])
            self.assertEqual(
                result["result"]["output"]["url"], fixtures.url(row) + "/output"
            )

    def test_different_tool_or_standard_version_is_excluded(self):
        self.publish("other-video")
        first, second, third = self.group(KEY, "other-video", KEY)
        a = self.complete(first)
        b = self.complete(second)
        self.publish(base=1)
        c = self.complete(third)
        for row in (a, b, c):
            self.assertIsNone(self.read(row)["comparison"])

    def test_non_video_output_is_excluded(self):
        first, second = self.group(KEY, KEY)
        a = self.complete(first)
        b = self.complete(second, output=False)
        self.assertEqual(self.upload(b, "output", WHITE, "out.png").status_code, 200)
        self.assertIsNone(self.read(a)["comparison"])
        self.assertIsNone(self.read(b)["comparison"])
