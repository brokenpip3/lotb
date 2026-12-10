import sqlite3

import pytest

from lotb.plugins._llm.memory import MemoryFact
from lotb.plugins._llm.memory import MemoryStore


def test_recall_is_scoped_and_forget_invalidates_claim():
  store = MemoryStore(sqlite3.connect(":memory:"))
  for scope, value in [((1, 7), "nine AM"), ((2, 7), "noon")]:
    store.enqueue(scope, 1, "The Juventus watch party starts at " + value)
    job = store.claim()
    assert job is not None
    store.complete(job, [MemoryFact("Juventus watch party", "starts at", value)])
  assert store.recall((1, 7), "When does the Juventus watch party start?") == ["Juventus watch party starts at nine AM"]
  assert store.recall((2, 7), "Juventus watch party") == ["Juventus watch party starts at noon"]
  store.enqueue((1, 7), 2, "The Juventus watch party starts at ten AM")
  job = store.claim()
  assert job is not None
  store.forget((1, 7))
  store.complete(job, [MemoryFact("Juventus watch party", "starts at", "ten AM")])
  assert store.recall((1, 7), "Juventus watch party") == []
  assert store.recall((2, 7), "Juventus watch party") == ["Juventus watch party starts at noon"]


def test_reclaimed_job_rejects_stale_result(tmp_path):
  path = tmp_path / "memory.db"
  first = MemoryStore(sqlite3.connect(path))
  first.enqueue((1, 7), 1, "The Juventus watch party starts at nine AM")
  original = first.claim()
  assert original is not None

  second = MemoryStore(sqlite3.connect(path))
  assert second.claim() is None
  with second.db:
    second.db.execute("UPDATE assistant_memory_jobs SET available_at = 0")
  reclaimed = second.claim()
  assert reclaimed is not None
  assert reclaimed.attempt == original.attempt + 1
  first.complete(original, [MemoryFact("Juventus watch party", "starts at", "noon")])
  second.complete(reclaimed, [MemoryFact("Juventus watch party", "starts at", "nine AM")])
  assert first.recall((1, 7), "Juventus watch party") == ["Juventus watch party starts at nine AM"]


def test_recall_fixture_covers_names_aliases_and_paraphrases():
  store = MemoryStore(sqlite3.connect(":memory:"))
  scope = (-100, 7)
  store.enqueue(scope, 1, "Juventus, also called the Old Lady, starts at nine AM.")
  job = store.claim()
  assert job is not None
  store.complete(
    job,
    [
      MemoryFact("Old Lady", "alias of", "Juventus"),
      MemoryFact("Juventus", "starts at", "nine AM"),
    ],
  )
  expected = ["Juventus starts at nine AM"]
  assert store.recall(scope, "Juventus") == expected
  assert store.recall(scope, "What time does Old Lady kick off?") == expected
  assert store.recall(scope, "When do the Bianconeri play?") == []


def test_correction_wins_over_older_work():
  store = MemoryStore(sqlite3.connect(":memory:"))
  scope = (1, 7)
  for source, value, correction in [(1, "nine AM", False), (3, "ten AM", True), (2, "noon", False)]:
    store.enqueue(scope, source, value)
    job = store.claim()
    assert job is not None
    store.complete(job, [MemoryFact("Juventus watch party", "starts at", value, correction)])
  store.maintain()
  assert store.recall(scope, "Juventus watch party") == ["Juventus watch party starts at ten AM"]


def test_database_rejects_cross_chat_edge():
  store = MemoryStore(sqlite3.connect(":memory:"))
  for scope in [(1, 7), (2, 7)]:
    store.enqueue(scope, 1, "The Juventus watch party starts at nine AM")
    job = store.claim()
    assert job is not None
    store.complete(job, [MemoryFact("Juventus watch party", "starts at", "nine AM")])
  subject = store.db.execute(
    "SELECT id FROM assistant_memory_nodes WHERE chat_id = 1 AND name = 'Juventus watch party'"
  ).fetchone()[0]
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
  store.enqueue(scope, 1, "The Juventus derby kicks off at 9 AM")
  first = store.claim()
  assert first is not None
  store.complete(first, [MemoryFact("Juventus", "kickoff is at", "9 AM")])
  text = "Correction: Juventus derby starts at 10 AM, replacing the previous 9 AM start"
  store.enqueue(scope, 2, text)
  second = store.claim()
  assert second is not None
  output = (
    '[{"subject":"Juventus derby","relation":"match start","target":"10 AM",'
    '"evidence":"replacing the previous 9 AM start","correction":true,"replaces":1}]'
  )
  facts = parse_facts(output, text, [MemoryFact("Juventus", "kickoff is at", "9 AM")])
  store.complete(second, facts)
  assert store.recall(scope, "Juventus") == ["Juventus kickoff is at 10 AM"]


@pytest.mark.parametrize(
  ("output", "error"),
  [
    ('{"subject":"Juventus watch party"}', ValueError),
    ('["Juventus watch party"]', TypeError),
    (
      '[{"subject":"Juventus watch party","relation":"is","target":"8 PM","evidence":"Inter kicks off at eight","correction":false}]',
      ValueError,
    ),
    (
      '[{"subject":"Juventus watch party","relation":"is","target":"8 PM","evidence":"Juventus watch party is at 8 PM","correction":true,"replaces":2}]',
      ValueError,
    ),
  ],
)
def test_memory_extraction_rejects_invalid_facts(output, error):
  from lotb.plugins._llm.memory_jobs import parse_facts

  with pytest.raises(error, match="Invalid memory"):
    parse_facts(output, "The Juventus watch party is at 8 PM", [MemoryFact("Juventus watch party", "is", "7 PM")])
