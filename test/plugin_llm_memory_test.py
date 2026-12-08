import sqlite3

from lotb.plugins._llm.memory import MemoryFact
from lotb.plugins._llm.memory import MemoryStore


def test_recall_is_scoped_and_forget_invalidates_claim():
  store = MemoryStore(sqlite3.connect(":memory:"))
  for scope, value in [((1, 7), "nine AM"), ((2, 7), "noon")]:
    store.enqueue(scope, 1, "The release starts at " + value)
    job = store.claim()
    assert job is not None
    store.complete(job, [MemoryFact("release", "starts at", value)])
  assert store.recall((1, 7), "When does the release start?") == ["release starts at nine AM"]
  assert store.recall((2, 7), "release") == ["release starts at noon"]
  store.enqueue((1, 7), 2, "The release starts at ten AM")
  job = store.claim()
  assert job is not None
  store.forget((1, 7))
  store.complete(job, [MemoryFact("release", "starts at", "ten AM")])
  assert store.recall((1, 7), "release") == []
  assert store.recall((2, 7), "release") == ["release starts at noon"]


def test_reclaimed_job_rejects_stale_result(tmp_path):
  path = tmp_path / "memory.db"
  first = MemoryStore(sqlite3.connect(path))
  first.enqueue((1, 7), 1, "The release starts at nine AM")
  original = first.claim()
  assert original is not None

  second = MemoryStore(sqlite3.connect(path))
  assert second.claim() is None
  with second.db:
    second.db.execute("UPDATE assistant_memory_jobs SET available_at = 0")
  reclaimed = second.claim()
  assert reclaimed is not None
  assert reclaimed.attempt == original.attempt + 1
  first.complete(original, [MemoryFact("release", "starts at", "noon")])
  second.complete(reclaimed, [MemoryFact("release", "starts at", "nine AM")])
  assert first.recall((1, 7), "release") == ["release starts at nine AM"]


def test_recall_fixture_covers_names_aliases_and_paraphrases():
  store = MemoryStore(sqlite3.connect(":memory:"))
  scope = (-100, 7)
  store.enqueue(scope, 1, "Project Night Shift, also called Lantern, starts at nine AM.")
  job = store.claim()
  assert job is not None
  store.complete(
    job,
    [
      MemoryFact("Lantern", "alias of", "Night Shift"),
      MemoryFact("Night Shift", "starts at", "nine AM"),
    ],
  )
  expected = ["Night Shift starts at nine AM"]
  assert store.recall(scope, "Night Shift") == expected
  assert store.recall(scope, "What time does Lantern kick off?") == expected
  assert store.recall(scope, "When is the overnight rollout?") == []


def test_correction_wins_over_older_work():
  store = MemoryStore(sqlite3.connect(":memory:"))
  scope = (1, 7)
  for source, value, correction in [(1, "nine AM", False), (3, "ten AM", True), (2, "noon", False)]:
    store.enqueue(scope, source, value)
    job = store.claim()
    assert job is not None
    store.complete(job, [MemoryFact("release", "starts at", value, correction)])
  store.maintain()
  assert store.recall(scope, "release") == ["release starts at ten AM"]


def test_database_rejects_cross_chat_edge():
  import pytest

  store = MemoryStore(sqlite3.connect(":memory:"))
  for scope in [(1, 7), (2, 7)]:
    store.enqueue(scope, 1, "The release starts at nine AM")
    job = store.claim()
    assert job is not None
    store.complete(job, [MemoryFact("release", "starts at", "nine AM")])
  subject = store.db.execute("SELECT id FROM assistant_memory_nodes WHERE chat_id = 1 AND name = 'release'").fetchone()[
    0
  ]
  target = store.db.execute("SELECT id FROM assistant_memory_nodes WHERE chat_id = 2 AND name = 'nine AM'").fetchone()[
    0
  ]
  with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
    store.db.execute(
      """INSERT INTO assistant_memory_edges(chat_id, user_id, subject, relation, target, source_message)
         VALUES (1, 7, ?, 'starts at', ?, 1)""",
      (subject, target),
    )


def test_extraction_reuses_the_existing_fact_key_for_a_correction():
  from lotb.plugins._llm.memory_jobs import parse_facts

  store = MemoryStore(sqlite3.connect(":memory:"))
  scope = (1, 7)
  store.enqueue(scope, 1, "Project Night Shift starts at 9 AM")
  first = store.claim()
  assert first is not None
  store.complete(first, [MemoryFact("Night Shift", "release starts at", "9 AM")])
  text = "Correction: Night Shift release starts at 10 AM, replacing the previous 9 AM start"
  store.enqueue(scope, 2, text)
  second = store.claim()
  assert second is not None
  output = (
    '[{"subject":"Night Shift release","relation":"launch time","target":"10 AM",'
    '"evidence":"replacing the previous 9 AM start","correction":true,"replaces":1}]'
  )
  facts = parse_facts(output, text, [MemoryFact("Night Shift", "release starts at", "9 AM")])
  store.complete(second, facts)
  assert store.recall(scope, "Night Shift") == ["Night Shift release starts at 10 AM"]
