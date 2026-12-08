import re
import sqlite3
import time
from dataclasses import dataclass

Scope = tuple[int, int]
MAX_ATTEMPTS = 3
LEASE_SECONDS = 90


@dataclass(frozen=True)
class MemoryJob:
  id: int
  scope: Scope
  generation: int
  attempt: int
  text: str


@dataclass(frozen=True)
class MemoryFact:
  subject: str
  relation: str
  target: str
  correction: bool = False


class MemoryStore:
  def __init__(self, connection: sqlite3.Connection):
    self.db = connection
    self.db.execute("PRAGMA foreign_keys = ON")
    self.db.executescript("""
      BEGIN;
      CREATE TABLE IF NOT EXISTS assistant_memory_scopes (
        chat_id INTEGER, user_id INTEGER, generation INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (chat_id, user_id)
      ) WITHOUT ROWID;
      CREATE TABLE IF NOT EXISTS assistant_memory_nodes (
        id INTEGER PRIMARY KEY, chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
        name TEXT NOT NULL, normalized TEXT NOT NULL,
        scope_token TEXT GENERATED ALWAYS AS (printf('c%016xu%016x', chat_id, user_id)) VIRTUAL,
        UNIQUE (chat_id, user_id, normalized), UNIQUE (chat_id, user_id, id)
      );
      CREATE VIRTUAL TABLE IF NOT EXISTS assistant_memory_search USING fts5(name, scope_token, content='assistant_memory_nodes', content_rowid='id');
      CREATE TRIGGER IF NOT EXISTS assistant_memory_node_insert AFTER INSERT ON assistant_memory_nodes BEGIN
        INSERT INTO assistant_memory_search(rowid, name, scope_token) VALUES (new.id, new.name, new.scope_token);
      END;
      CREATE TRIGGER IF NOT EXISTS assistant_memory_node_delete AFTER DELETE ON assistant_memory_nodes BEGIN
        INSERT INTO assistant_memory_search(assistant_memory_search, rowid, name, scope_token) VALUES ('delete', old.id, old.name, old.scope_token);
      END;
      CREATE TABLE IF NOT EXISTS assistant_memory_edges (
        chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL, subject INTEGER NOT NULL,
        relation TEXT NOT NULL, target INTEGER NOT NULL, source_message INTEGER NOT NULL,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        corrected INTEGER NOT NULL DEFAULT 0, conflicted INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (chat_id, user_id, subject, relation, target),
        FOREIGN KEY (chat_id, user_id, subject) REFERENCES assistant_memory_nodes(chat_id, user_id, id),
        FOREIGN KEY (chat_id, user_id, target) REFERENCES assistant_memory_nodes(chat_id, user_id, id)
      ) WITHOUT ROWID;
      CREATE INDEX IF NOT EXISTS assistant_memory_edges_target ON assistant_memory_edges(chat_id, user_id, target);
      CREATE TABLE IF NOT EXISTS assistant_memory_jobs (
        id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
        message_id INTEGER NOT NULL, generation INTEGER NOT NULL, text TEXT,
        attempts INTEGER NOT NULL DEFAULT 0, available_at REAL NOT NULL DEFAULT 0,
        UNIQUE (chat_id, user_id, message_id)
      );
      CREATE INDEX IF NOT EXISTS assistant_memory_jobs_ready ON assistant_memory_jobs(available_at, id) WHERE text IS NOT NULL;
      CREATE INDEX IF NOT EXISTS assistant_memory_jobs_scope ON assistant_memory_jobs(chat_id, user_id, id) WHERE text IS NOT NULL;
      COMMIT;
    """)

  def generation(self, scope: Scope) -> int:
    row = self.db.execute(
      "SELECT generation FROM assistant_memory_scopes WHERE chat_id = ? AND user_id = ?", scope
    ).fetchone()
    return row[0] if row else 0

  def enqueue(self, scope: Scope, message_id: int, text: str, *, generation: int | None = None) -> None:
    with self.db:
      self.db.execute("INSERT OR IGNORE INTO assistant_memory_scopes(chat_id, user_id) VALUES (?, ?)", scope)
      current = self.generation(scope)
      if generation is not None and current != generation:
        return
      self.db.execute(
        """INSERT OR IGNORE INTO assistant_memory_jobs(chat_id, user_id, message_id, generation, text)
           VALUES (?, ?, ?, ?, ?)""",
        (*scope, message_id, current, text[:2000]),
      )

  def claim(self) -> MemoryJob | None:
    now = time.time()
    with self.db:
      self.db.execute(
        "UPDATE assistant_memory_jobs SET text = NULL WHERE text IS NOT NULL AND attempts >= ? AND available_at <= ?",
        (MAX_ATTEMPTS, now),
      )
      row = self.db.execute(
        """UPDATE assistant_memory_jobs SET attempts = attempts + 1, available_at = ?
           WHERE id = (
             SELECT j.id FROM assistant_memory_jobs j
             WHERE j.text IS NOT NULL AND j.available_at <= ?
               AND NOT EXISTS (
                 SELECT 1 FROM assistant_memory_jobs earlier
                 WHERE earlier.chat_id = j.chat_id AND earlier.user_id = j.user_id
                   AND earlier.id < j.id AND earlier.text IS NOT NULL
               )
             ORDER BY j.available_at, j.id LIMIT 1
           )
           RETURNING id, chat_id, user_id, generation, attempts, text""",
        (now + LEASE_SECONDS, now),
      ).fetchone()
    return MemoryJob(row[0], (row[1], row[2]), row[3], row[4], row[5]) if row else None

  def retry(self, job: MemoryJob) -> None:
    with self.db:
      self.db.execute(
        """UPDATE assistant_memory_jobs SET available_at = ?, text = CASE WHEN attempts >= ? THEN NULL ELSE text END
           WHERE id = ? AND attempts = ? AND text IS NOT NULL""",
        (time.time() + 30 * job.attempt, MAX_ATTEMPTS, job.id, job.attempt),
      )

  def _node(self, scope: Scope, name: str) -> int:
    normalized = " ".join(name.casefold().split())
    self.db.execute(
      "INSERT OR IGNORE INTO assistant_memory_nodes(chat_id, user_id, name, normalized) VALUES (?, ?, ?, ?)",
      (*scope, name, normalized),
    )
    row = self.db.execute(
      "SELECT id FROM assistant_memory_nodes WHERE chat_id = ? AND user_id = ? AND normalized = ?",
      (*scope, normalized),
    ).fetchone()
    return int(row[0])

  def complete(self, job: MemoryJob, facts: list[MemoryFact]) -> None:
    with self.db:
      row = self.db.execute(
        """UPDATE assistant_memory_jobs SET text = NULL
           WHERE id = ? AND attempts = ? AND generation = ? AND available_at > ? AND text IS NOT NULL
           RETURNING message_id""",
        (job.id, job.attempt, job.generation, time.time()),
      ).fetchone()
      if row is None:
        return
      for fact in facts:
        subject = self._node(job.scope, fact.subject)
        target = self._node(job.scope, fact.target)
        relation = " ".join(fact.relation.casefold().split())
        if fact.correction:
          self.db.execute(
            """DELETE FROM assistant_memory_edges
               WHERE chat_id = ? AND user_id = ? AND subject = ? AND relation = ? AND source_message <= ?""",
            (*job.scope, subject, relation, row[0]),
          )
        self.db.execute(
          """INSERT INTO assistant_memory_edges(chat_id, user_id, subject, relation, target, source_message, corrected)
             SELECT ?, ?, ?, ?, ?, ?, ?
             WHERE NOT EXISTS (
               SELECT 1 FROM assistant_memory_edges
               WHERE chat_id = ? AND user_id = ? AND subject = ? AND relation = ?
                 AND corrected = 1 AND source_message > ?
             )
             ON CONFLICT(chat_id, user_id, subject, relation, target) DO UPDATE SET
               source_message = excluded.source_message, updated_at = CURRENT_TIMESTAMP,
               corrected = MAX(corrected, excluded.corrected)
             WHERE excluded.source_message >= source_message""",
          (*job.scope, subject, relation, target, row[0], fact.correction, *job.scope, subject, relation, row[0]),
        )

  def recall(self, scope: Scope, text: str) -> list[str]:
    return [
      f"{subject} {relation} {target}" + (" (conflicting records)" if conflicted else "")
      for subject, relation, target, conflicted in self._recall_rows(scope, text)
    ]

  def correction_candidates(self, scope: Scope, text: str) -> list[MemoryFact]:
    return [MemoryFact(subject, relation, target) for subject, relation, target, _ in self._recall_rows(scope, text)]

  def _recall_rows(self, scope: Scope, text: str) -> list[tuple[str, str, str, int]]:
    terms = list(dict.fromkeys(re.findall(r"[^\W_]+", text[:2000].casefold())))[:32]
    if not terms:
      return []
    query = " OR ".join(f'"{term}"' for term in terms)
    mask = (1 << 64) - 1
    token = f"c{scope[0] & mask:016x}u{scope[1] & mask:016x}"
    query = f'scope_token : "{token}" AND name : ({query})'
    return self.db.execute(
      """WITH seeds AS (
           SELECT n.id FROM assistant_memory_search f JOIN assistant_memory_nodes n ON n.id = f.rowid
           WHERE assistant_memory_search MATCH ? AND n.chat_id = ? AND n.user_id = ?
           ORDER BY f.rank, n.id LIMIT 12
         ), related AS (
           SELECT id FROM seeds
           UNION
           SELECT target FROM assistant_memory_edges
           WHERE chat_id = ? AND user_id = ? AND relation = 'alias of' AND subject IN seeds
         )
         SELECT s.name, e.relation, t.name, e.conflicted FROM assistant_memory_edges e
         JOIN assistant_memory_nodes s ON s.id = e.subject
         JOIN assistant_memory_nodes t ON t.id = e.target
         WHERE e.chat_id = ? AND e.user_id = ?
           AND e.relation != 'alias of' AND (e.subject IN related OR e.target IN related)
         ORDER BY e.source_message DESC, e.subject, e.relation, e.target LIMIT 8""",
      (query, *scope, *scope, *scope),
    ).fetchall()

  def maintain(self) -> None:
    with self.db:
      self.db.execute("""
        UPDATE assistant_memory_edges AS e SET conflicted = EXISTS (
          SELECT 1 FROM assistant_memory_edges x
          WHERE x.chat_id = e.chat_id AND x.user_id = e.user_id AND x.subject = e.subject
            AND x.relation = e.relation AND x.target != e.target
            AND e.relation != 'alias of'
        )
      """)
      self.db.execute("""
        DELETE FROM assistant_memory_nodes AS n
        WHERE NOT EXISTS (SELECT 1 FROM assistant_memory_edges e
          WHERE e.chat_id = n.chat_id AND e.user_id = n.user_id AND e.subject = n.id)
          AND NOT EXISTS (SELECT 1 FROM assistant_memory_edges e
          WHERE e.chat_id = n.chat_id AND e.user_id = n.user_id AND e.target = n.id)
      """)

  def forget(self, scope: Scope) -> None:
    with self.db:
      self.db.execute(
        """INSERT INTO assistant_memory_scopes(chat_id, user_id, generation) VALUES (?, ?, 1)
           ON CONFLICT(chat_id, user_id) DO UPDATE SET generation = generation + 1""",
        scope,
      )
      self.db.execute("DELETE FROM assistant_memory_jobs WHERE chat_id = ? AND user_id = ?", scope)
      self.db.execute("DELETE FROM assistant_memory_edges WHERE chat_id = ? AND user_id = ?", scope)
      self.db.execute("DELETE FROM assistant_memory_nodes WHERE chat_id = ? AND user_id = ?", scope)
