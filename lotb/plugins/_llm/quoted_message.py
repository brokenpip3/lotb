from base64 import b64encode
from typing import Any
from typing import TYPE_CHECKING

from telegram import Bot
from telegram import Update
from telegram.constants import ChatType
from telegram.error import TelegramError

if TYPE_CHECKING:
  from lotb.common.plugin_class import PluginBase

MAX_PHOTO_BYTES = 10 * 1024 * 1024


async def quoted_content(text: str, update: Update, bot: Bot, plugin: "PluginBase") -> str | list[dict[str, Any]]:
  reply = update.message.reply_to_message if update.message else None
  if reply is None:
    return text

  quoted_text = reply.text or reply.caption
  if isinstance(quoted_text, str) and quoted_text:
    text += f"\n\nQuoted message:\n{quoted_text}"
  if not isinstance(reply.photo, (list, tuple)) or not reply.photo:
    return text

  chat = update.effective_chat
  if (
    chat is None
    or not plugin.group_is_authorized(update)
    or (
      chat.type != ChatType.PRIVATE
      and (chat.type not in (ChatType.GROUP, ChatType.SUPERGROUP) or not plugin.auth_group_enabled)
    )
  ):
    raise ValueError("Quoted photos require a private chat or an explicitly allowed group.")

  sizes = [size for size in reply.photo if size.file_size is None or size.file_size <= MAX_PHOTO_BYTES]
  if not sizes:
    raise ValueError("The quoted photo exceeds the 10 MiB limit.")
  photo = max(sizes, key=lambda size: size.width * size.height)
  try:
    file = await bot.get_file(photo.file_id)
    if file.file_size is not None and file.file_size > MAX_PHOTO_BYTES:
      raise ValueError("The quoted photo exceeds the 10 MiB limit.")
    contents = await file.download_as_bytearray()
  except TelegramError as error:
    raise ValueError("Could not download the quoted photo from Telegram.") from error
  if len(contents) > MAX_PHOTO_BYTES:
    raise ValueError("The quoted photo exceeds the 10 MiB limit.")

  if contents.startswith(b"\xff\xd8\xff"):
    media_type = "image/jpeg"
  elif contents.startswith(b"\x89PNG\r\n\x1a\n"):
    media_type = "image/png"
  elif contents.startswith(b"RIFF") and contents[8:12] == b"WEBP":
    media_type = "image/webp"
  else:
    raise ValueError("The quoted photo has an unsupported image format.")
  encoded = b64encode(contents).decode("ascii")
  return [
    {"type": "text", "text": text},
    {"type": "image_url", "image_url": {"url": f"data:{media_type};base64,{encoded}"}},
  ]
