import importlib
from unittest.mock import AsyncMock
from unittest.mock import MagicMock
from unittest.mock import patch

import pytest

from lotb.common.tools import LocalToolRegistry


def load_plugin(name, tmp_path, user_id):
  plugin = importlib.import_module(f"lotb.plugins.{name}").Plugin()
  config = MagicMock()
  config.get.side_effect = lambda key, default=None: {
    "core.database": ":memory:",
    "core.admins": [user_id],
    "plugins.memo": {key: str(tmp_path / key) for key in ["todo", "book", "series", "film", "generic"]},
    "plugins.readwise": {"token": "test"},
  }.get(key, default)
  if name == "memo":
    (tmp_path / "todo").mkdir(exist_ok=True)
    (tmp_path / "generic").mkdir(exist_ok=True)
  plugin.set_config(config)
  with patch("lotb.plugins.readwise.Plugin.check_token_validity", return_value=True):
    plugin.initialize()
  return plugin


@pytest.mark.asyncio
@pytest.mark.parametrize(
  "name,tool,args",
  [
    ("notes", "lotb_notes_add", {"text": "Buy coffee"}),
    ("notes", "lotb_notes_list", {}),
    ("quote", "lotb_quote_add", {}),
    ("memo", "lotb_memo_save", {"text": "Buy coffee", "category": "generic"}),
    ("welcome", "lotb_welcome_send", {"message": "Hello"}),
    ("socialfix", "lotb_socialfix_fix", {"url": "https://x.com/user/status/42"}),
    ("tickets18", "lotb_tickets18_list", {}),
  ],
)
async def test_plugin_tool_actions(name, tool, args, tmp_path, mock_update, mock_context):
  plugin = load_plugin(name, tmp_path, mock_update.effective_user.id)
  mock_update.message.reply_to_message = MagicMock(text="A real quote")
  mock_update.message.reply_to_message.from_user.full_name = "Actual author"
  result = await LocalToolRegistry({name: plugin}).execute(tool, args, mock_update, mock_context)
  assert result.ok, result.error
  if name != "welcome":
    mock_update.message.reply_text.assert_not_awaited()
  if name == "quote":
    assert plugin.db_cursor.execute("SELECT quote FROM quotes").fetchone()[0] == "A real quote\n\n- Actual author"


@pytest.mark.asyncio
async def test_notes_tool_ownership(tmp_path, mock_update, mock_context):
  plugin = load_plugin("notes", tmp_path, mock_update.effective_user.id)
  plugin.execute_query(
    "INSERT INTO notes (user_id, note) VALUES (?, ?)", (mock_update.effective_user.id + 1, "Private")
  )
  registry = LocalToolRegistry({"notes": plugin})
  assert (await registry.execute("lotb_notes_list", {}, mock_update, mock_context)).data["notes"] == []
  assert not (await registry.execute("lotb_notes_delete", {"note_id": 1}, mock_update, mock_context)).ok
  assert plugin.db_cursor.execute("SELECT COUNT(*) FROM notes").fetchone()[0] == 1
  plugin.admin_ids = []
  assert registry.definitions(mock_update) == []


@pytest.mark.asyncio
async def test_readwise_tool_failure(tmp_path, mock_update, mock_context):
  plugin = load_plugin("readwise", tmp_path, mock_update.effective_user.id)
  with patch("lotb.plugins.readwise.httpx.AsyncClient") as client:
    client.return_value.__aenter__.return_value.post = AsyncMock(return_value=MagicMock(status_code=500))
    result = await LocalToolRegistry({"readwise": plugin}).execute(
      "lotb_readwise_save", {"url": "https://example.com"}, mock_update, mock_context
    )
  assert not result.ok
  assert "Readwise" in result.error
  mock_update.message.reply_text.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("prefix", ["/", "!"])
async def test_notes_command_and_tool_share_actions(prefix, tmp_path, mock_update, mock_context):
  plugin = load_plugin("notes", tmp_path, mock_update.effective_user.id)
  mock_update.message.text = f"{prefix}notes add Buy coffee"
  await plugin.execute(mock_update, mock_context)
  result = await LocalToolRegistry({"notes": plugin}).execute("lotb_notes_list", {}, mock_update, mock_context)
  assert result.data["notes"] == [{"id": 1, "text": "Buy coffee"}]


@pytest.mark.asyncio
async def test_quote_and_subscription_chat_isolation(tmp_path, mock_update, mock_context):
  quote = load_plugin("quote", tmp_path, mock_update.effective_user.id)
  tickets = load_plugin("tickets18", tmp_path, mock_update.effective_user.id)
  quote.execute_query(
    "INSERT INTO quotes (user_id, chat_id, quote) VALUES (?, ?, ?)",
    (mock_update.effective_user.id, mock_update.effective_chat.id + 1, "Other chat"),
  )
  tickets.execute_query(
    "INSERT INTO tickets18_subscriptions (chat_id, venue, weekday) VALUES (?, ?, ?)",
    (mock_update.effective_chat.id + 1, "https://cinema.18tickets.it", "monday"),
  )
  registry = LocalToolRegistry({"quote": quote, "tickets18": tickets})
  assert not (await registry.execute("lotb_quote_random", {}, mock_update, mock_context)).ok
  assert not (await registry.execute("lotb_quote_find", {"term": "Other"}, mock_update, mock_context)).ok
  listed = await registry.execute("lotb_tickets18_list", {}, mock_update, mock_context)
  assert listed.data["subscriptions"] == []
  assert not (await registry.execute("lotb_tickets18_remove", {"subscription_id": 1}, mock_update, mock_context)).ok
  assert tickets.db_cursor.execute("SELECT COUNT(*) FROM tickets18_subscriptions").fetchone()[0] == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("status,ok", [(200, True), (201, True), (500, False)])
async def test_readwise_tool_outcomes(status, ok, tmp_path, mock_update, mock_context):
  plugin = load_plugin("readwise", tmp_path, mock_update.effective_user.id)
  with patch("lotb.plugins.readwise.httpx.AsyncClient") as client:
    client.return_value.__aenter__.return_value.post = AsyncMock(return_value=MagicMock(status_code=status))
    result = await LocalToolRegistry({"readwise": plugin}).execute(
      "lotb_readwise_save", {"url": "https://example.com"}, mock_update, mock_context
    )
  assert result.ok is ok
  plugin.admin_ids = []
  assert LocalToolRegistry({"readwise": plugin}).definitions(mock_update) == []


@pytest.mark.asyncio
async def test_daily_briefing_is_private_and_scoped(tmp_path, mock_update, mock_context):
  from datetime import datetime
  from datetime import timedelta

  from lotb.plugins.llm import Plugin as LLMPlugin

  user_id = mock_update.effective_user.id
  chat_id = mock_update.effective_chat.id
  llm = LLMPlugin()
  config = MagicMock()
  config.get.side_effect = lambda key, default=None: {
    "plugins.llm": {"assistant": True, "briefing": True, "model": "test", "apikey": "test"},
  }.get(key, default)
  llm.set_config(config)
  llm.initialize()
  notes = load_plugin("notes", tmp_path, user_id)
  reminders = load_plugin("remindme", tmp_path, user_id)
  llm.set_plugins({"llm": llm, "notes": notes, "remindme": reminders})
  notes.execute_query(
    "INSERT INTO notes(user_id, note) VALUES (?, ?), (?, ?)",
    (user_id, "Bring the Juventus scarf", user_id + 1, "Pack the Avengers comic"),
  )
  today = datetime.now().replace(hour=12, minute=0, second=0, microsecond=0)
  for chat, user, message, when in [
    (chat_id, user_id, "Check the Juventus lineup", today),
    (chat_id + 1, user_id, "Book group tickets for the derby", today),
    (chat_id, user_id + 1, "Pick up Thor's hammer", today),
    (chat_id, user_id, "Watch tomorrow's Juventus replay", today + timedelta(days=1)),
  ]:
    reminders.execute_query(
      """INSERT INTO reminders(chat_id, user_id, message, remind_at, original_message_id, requester_username)
         VALUES (?, ?, ?, ?, 0, '')""",
      (chat, user, message, when.isoformat(sep=" ")),
    )
  registry = LocalToolRegistry(llm.plugins)
  name = "lotb_daily_briefing"
  mock_update.effective_chat.type = "group"
  assert name not in {tool["function"]["name"] for tool in registry.definitions(mock_update)}
  assert not (await registry.execute(name, {}, mock_update, mock_context)).ok

  mock_update.effective_chat.type = "private"
  assert name in {tool["function"]["name"] for tool in registry.definitions(mock_update)}
  result = await registry.execute(name, {}, mock_update, mock_context)
  assert result.ok
  assert [entry["message"] for entry in result.data["reminders"]] == ["Check the Juventus lineup"]
  assert [entry["text"] for entry in result.data["notes"]] == ["Bring the Juventus scarf"]

  notes.admin_ids = []
  result = await registry.execute(name, {}, mock_update, mock_context)
  assert "notes" not in result.data
  assert "notes" in result.data["unavailable"]


@pytest.mark.asyncio
async def test_daily_briefing_job_is_opt_in_and_sends_only_to_allowed_admin(mock_context):
  from lotb.plugins.llm import Plugin as LLMPlugin

  plugin = LLMPlugin()
  queue = MagicMock()
  settings = {"assistant": True}
  config = MagicMock()
  config.get.side_effect = lambda key, default=None: {
    "core.admins": ["123", 456, 123, -100],
    "plugins.llm": settings,
  }.get(key, default)
  plugin.set_config(config)
  plugin.initialize()
  plugin.set_job_queue(queue)
  queue.run_daily.assert_not_called()
  assert plugin.get_tools() == []

  settings["briefing"] = True
  settings["auth_group_enabled"] = True
  settings["auth_groups_ids"] = [123]
  plugin.set_config(config)
  plugin.initialize()
  queue.get_jobs_by_name.return_value = ()
  plugin.set_job_queue(queue)
  queue.run_daily.assert_called_once()
  callback, scheduled_at = queue.run_daily.call_args.args
  assert scheduled_at.hour == 9
  assert scheduled_at.tzinfo is not None

  reminders = MagicMock()
  reminders.briefing_items.return_value = [{"remind_at": "2026-12-10 14:30:00", "message": "Check the Juventus lineup"}]
  plugin.set_plugins({"remindme": reminders})
  await callback(mock_context)
  mock_context.bot.send_message.assert_awaited_once()
  sent = mock_context.bot.send_message.call_args.kwargs
  assert sent["chat_id"] == 123
  assert "14:30" in sent["text"] and "Check the Juventus lineup" in sent["text"]
