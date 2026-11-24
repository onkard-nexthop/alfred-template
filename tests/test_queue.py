"""Shared tests for queue.py. Names come from the package, so the file is the same in every agent."""

import importlib
import json
import os
import threading
import time
from pathlib import Path

import pytest

PKG = next(p.parent.name for p in Path(__file__).resolve().parent.parent.glob("*/queue.py"))
Q = importlib.import_module(f"{PKG}.queue")
paths = importlib.import_module(f"{PKG}.paths")


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv(f"{PKG.upper()}_STATE_ROOT", str(tmp_path / "state"))
    paths.ensure_dirs()
    return tmp_path / "state"


def test_enqueue_claim_retire():
    a = Q.enqueue("chat", {"text": "hi"})
    b = Q.enqueue("refresh", {})
    assert {r.kind for r in Q.pending()} == {"chat", "refresh"}
    req = Q.claim("chat")
    assert req.id == a and req.payload == {"text": "hi"}
    assert req.path.parent.name == "claimed"
    assert Q.claim("chat") is None
    assert [r.id for r in Q.pending()] == [b]
    Q.retire(req)
    assert not req.path.exists() and Q.pending("chat") == []
    Q.retire(req)  # retiring twice is fine


def test_record_shape_and_origin():
    rid = Q.enqueue("chat", {"n": 1}, req_id="abc", origin="poll")
    assert rid == "abc"
    d = json.loads((paths.queue_dir() / "chat-abc.json").read_text())
    assert set(d) == {"id", "kind", "payload", "origin", "ts"}
    assert d["origin"] == "poll" and abs(d["ts"] - time.time()) < 5
    r = Q.pending("chat")[0]
    assert (r.origin, r.id, r.kind) == ("poll", "abc", "chat") and r.ts == d["ts"]
    Q.enqueue("chat", {}, req_id="def")
    assert json.loads((paths.queue_dir() / "chat-def.json").read_text())["origin"] == ""


def test_old_records_load():
    (paths.queue_dir() / "chat-0001.json").write_text(json.dumps({"id": "0001", "kind": "chat", "payload": {"a": 1}, "created": 123.5}))
    (paths.queue_dir() / "chat-0002.json").write_text(json.dumps({"id": "0002", "kind": "chat"}))
    (paths.queue_dir() / "chat-0003.json").write_text("{broken")
    (paths.queue_dir() / "chat-0004.json").write_text("[]")
    got = Q.pending("chat")
    assert [r.id for r in got] == ["0001", "0002"]
    assert got[0].ts == 123.5 and got[0].origin == "" and got[0].extra == {} and got[1].payload == {}


def test_claim_order_is_oldest_first():
    ids = [Q.enqueue("chat", {"n": i}) for i in range(5)]
    assert [Q.claim("chat").id for _ in range(5)] == ids


def test_claim_any_kind_takes_the_oldest():
    a = Q.enqueue("chat", {})
    Q.enqueue("refresh", {})
    assert Q.claim().id == a


def test_two_claimers_never_share_a_request():
    for i in range(30):
        Q.enqueue("chat", {"n": i})
    won: list[str] = []
    lock = threading.Lock()

    def worker():
        while True:
            r = Q.claim("chat")
            if r is None:
                return
            with lock:
                won.append(r.id)

    ts = [threading.Thread(target=worker) for _ in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(won) == 30 and len(set(won)) == 30


def test_claim_race_on_one_file_has_one_winner():
    Q.enqueue("chat", {})
    item = Q.pending("chat")[0]
    twin = Q.pending("chat")[0]
    assert Q.claim_item(item) is not None
    assert Q.claim_item(twin) is None  # the file already moved


def test_claim_item_takes_a_specific_pending_request():
    Q.enqueue("prep", {"n": 1})
    second = Q.enqueue("prep", {"n": 2})
    pick = next(r for r in Q.pending("prep") if r.id == second)
    got = Q.claim_item(pick)
    assert got is not None and got.id == second
    assert [r.payload["n"] for r in Q.pending("prep")] == [1]


def test_enqueue_is_atomic_no_partial_files_visible():
    Q.enqueue("chat", {"x": "y" * 10000})
    assert not list(paths.queue_dir().glob(".*tmp"))
    assert json.loads(next(paths.queue_dir().glob("chat-*.json")).read_text())["payload"]["x"].startswith("yyy")


def test_annotate_and_claimed_by_job():
    rid = Q.enqueue("prep", {"pr": 1})
    other = Q.enqueue("prep", {"pr": 2})
    item = Q.claim("prep")
    Q.annotate(item, job=42, note="x")
    assert item.extra == {"job": 42, "note": "x"}
    d = json.loads(item.path.read_text())
    assert d["job"] == 42 and d["id"] == rid and d["payload"] == {"pr": 1}
    assert not list((paths.queue_dir() / "claimed").glob(".*tmp"))
    assert Q.claimed(42).id == rid and Q.claimed("42").id == rid
    assert Q.claimed(43) is None
    Q.claim("prep")
    assert Q.claimed(other).id == other  # no annotation: matches on the id
    assert Q.claimed(rid) is None  # an annotated file matches its job, not its id


def test_annotate_needs_a_claimed_item():
    Q.enqueue("chat", {})
    item = Q.pending("chat")[0]
    item.path = None
    with pytest.raises(ValueError):
        Q.annotate(item, job=1)


def test_claimed_ignores_pending_and_missing():
    Q.enqueue("chat", {}, req_id="p1")
    assert Q.claimed("p1") is None
    assert Q.claimed("nothing") is None


def test_recover_moves_claimed_back_and_drops_annotations():
    a = Q.enqueue("prep", {"n": 1})
    b = Q.enqueue("refresh", {})
    c = Q.enqueue("chat", {})
    for _ in range(3):
        Q.annotate(Q.claim(), job=9)
    assert Q.pending() == []
    got = Q.recover(kinds=("prep", "chat"))
    assert sorted(r.id for r in got) == sorted([a, c])
    assert sorted(r.id for r in Q.pending()) == sorted([a, c])
    assert all(r.extra == {} for r in Q.pending())
    assert Q.claimed(b) is None and Q.claimed(9) is not None  # refresh is still claimed
    again = Q.pending("prep")[0]
    assert again.ts > 0 and again.payload == {"n": 1}


def test_recover_skip_and_all():
    Q.enqueue("post", {})
    Q.enqueue("chat", {})
    Q.claim("post")
    Q.claim("chat")
    assert [r.kind for r in Q.recover(skip=("post",))] == ["chat"]
    assert [r.kind for r in Q.recover()] == ["post"]
    assert Q.recover() == []


def test_recovered_request_can_be_claimed_again():
    rid = Q.enqueue("chat", {})
    Q.claim("chat")
    Q.recover()
    assert Q.claim("chat").id == rid


def test_prune_removes_only_old_claimed_files():
    Q.enqueue("chat", {})
    Q.enqueue("chat", {})
    old, new = Q.claim("chat"), Q.claim("chat")
    Q.enqueue("chat", {}, req_id="stillpending")
    past = time.time() - 3600
    os.utime(old.path, (past, past))
    assert Q.prune(600) == 1
    assert not old.path.exists() and new.path.exists()
    assert [r.id for r in Q.pending()] == ["stillpending"]
    assert Q.prune(600) == 0


def test_create_excl_is_exclusive():
    assert Q.create_excl("sweep-20260309T0700.json", {"slot": "20260309T0700"}, origin="cron") is True
    assert Q.create_excl("sweep-20260309T0700.json", {}) is False
    r = Q.pending("sweep")[0]
    assert r.id == "20260309T0700" and r.kind == "sweep" and r.origin == "cron" and r.payload == {"slot": "20260309T0700"}
    item = Q.claim("sweep")
    assert Q.create_excl("sweep-20260309T0700.json", {}) is False  # claimed counts as taken
    Q.retire(item)
    assert Q.create_excl("sweep-20260309T0700.json", {}) is True
    assert not list(paths.queue_dir().glob(".*tmp"))


def test_create_excl_one_winner_among_threads():
    wins = []

    def go():
        wins.append(Q.create_excl("sweep-s1.json", {}))

    ts = [threading.Thread(target=go) for _ in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert wins.count(True) == 1 and len(Q.pending("sweep")) == 1


def test_create_excl_rejects_a_bad_name():
    with pytest.raises(ValueError):
        Q.create_excl("sweep.json", {})


def test_count_and_asks():
    assert Q.count() == 0 and Q.asks() == 0
    Q.enqueue("chat", {})
    Q.enqueue("chat", {})
    Q.enqueue("prep", {})
    Q.enqueue("ask", {})
    assert Q.count() == 4
    assert Q.count(("chat",)) == 2
    assert Q.count(("chat", "prep")) == 3
    assert Q.count(("nothing",)) == 0
    assert Q.asks() == 1
    Q.claim("chat")
    assert Q.count() == 3  # claimed files do not count


def test_new_ids_sort_in_creation_order():
    ids = [Q.new_id() for _ in range(50)]
    assert ids == sorted(ids) and len(set(ids)) == 50


def test_claimed_all_lists_claimed_files_by_kind():
    a = Q.enqueue("prep", {"n": 1})
    b = Q.enqueue("chat", {"n": 2})
    Q.enqueue("prep", {"n": 3})
    assert Q.claimed_all() == []
    Q.claim_item(Q.pending("prep")[0])
    Q.claim_item(Q.pending("chat")[0])
    assert [r.id for r in Q.claimed_all()] == sorted([a, b], key=lambda i: i)
    assert [r.id for r in Q.claimed_all(("chat",))] == [b]
