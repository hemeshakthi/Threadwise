import re
from pathlib import Path
from datetime import datetime
from src.backend.parsers.base import BaseParser
from src.backend.models.message import ChatMessage, ParserResult

class WhatsAppParser(BaseParser):
    """
    Universal WhatsApp export parser supporting iOS and Android exports,
    12-hour/24-hour time formats (with or without seconds), multiline continuation,
    system notices, deleted/edited markers, and omitted media.
    """

    # Android patterns (with dash separator):
    # e.g.: 03/10/26, 9:14 PM - Sender: Message
    # or:   03/10/2026, 21:14 - Sender: Message
    # or:   2026-04-01, 10:00 - Sender: Message
    ANDROID_PATTERN = re.compile(
        r"^((?:\d{4}[/\.-]\d{1,2}[/\.-]\d{1,2}|\d{1,2}[/\.-]\d{1,2}[/\.-]\d{2,4})),?\s+(\d{1,2}:\d{2}(?::\d{2})?(?:\s?[aApP][mM])?(?:\s*(?:Z|[+-]\d{2}:?\d{2}|UTC|IST|EST|PST|GMT))?)\s+-\s+(.*)$"
    )

    # iOS patterns (with square brackets):
    # e.g.: [03/10/26, 9:14:15 PM] Sender: Message
    # or:   [2026-04-01, 21:14:15] Sender: Message
    IOS_PATTERN = re.compile(
        r"^\[((?:\d{4}[/\.-]\d{1,2}[/\.-]\d{1,2}|\d{1,2}[/\.-]\d{1,2}[/\.-]\d{2,4})),?\s+(\d{1,2}:\d{2}(?::\d{2})?(?:\s?[aApP][mM])?(?:\s*(?:Z|[+-]\d{2}:?\d{2}|UTC|IST|EST|PST|GMT))?)\]\s+(.*)$"
    )

    EXPLICIT_REACTION_RE = re.compile(
        r"^(.+?)\s+reacted\s+([^\s]+)\s+to\s+[\"\u201c](.+?)[\"\u201d]\s*$"
    )
    EXPLICIT_REPLY_PREFIX_RE = re.compile(
        r"^(?:\[Reply\s+to\s+([^:\]]+):\s*[\"\u201c](.+?)[\"\u201d]\]\s*(.+)|>\s*(?:([^:\n]+):\s*)?([^\n]+)\s*\n(.+))$",
        re.DOTALL | re.IGNORECASE,
    )

    # System notice markers (only matched on system lines without a clean sender prefix)
    SYSTEM_MARKERS = [
        "Messages and calls are end-to-end encrypted",
        "created group",
        "added you",
        "added ",
        " left",
        "removed ",
        "changed the subject",
        "changed the group",
        "changed this group",
        "security code changed",
        "joined using this group",
    ]

    def _parse_timestamp(self, date_str: str, time_str: str, is_day_first: bool = True) -> tuple[str | None, bool]:
        """
        Parses date and time strings into ISO 8601 format.
        Returns (iso_string, is_ambiguous).
        """
        date_str = date_str.replace(".", "/").replace("-", "/")
        time_str = time_str.strip()

        has_am_pm = bool(re.search(r"[aApP][mM]", time_str))

        # Normalize spacing before AM/PM (e.g. "9:14PM" -> "9:14 PM")
        time_str = re.sub(r"([aApP][mM])", r" \1", time_str).strip()
        time_str = re.sub(r"\s+", " ", time_str)

        date_parts = [int(p) for p in date_str.split("/") if p.isdigit()]
        if len(date_parts) != 3:
            return None, True

        p1, p2, p3 = date_parts
        if p1 >= 1000:
            # ISO format: YYYY/MM/DD
            year, month, day = p1, p2, p3
            is_ambiguous = False
        else:
            year = p3 + 2000 if p3 < 100 else p3
            is_ambiguous = (p1 <= 12 and p2 <= 12 and p1 != p2)
            if is_day_first:
                day, month = p1, p2
            else:
                month, day = p1, p2

            if not (1 <= month <= 12 and 1 <= day <= 31):
                day, month = month, day
                if not (1 <= month <= 12 and 1 <= day <= 31):
                    return None, True

        tz_suffix = ""
        tz_known = False
        tz_match = re.search(r"\s*(Z|[+-]\d{2}:?\d{2}|UTC|IST|EST|PST|GMT)\s*$", time_str, re.IGNORECASE)
        if tz_match:
            raw_tz = tz_match.group(1).upper()
            tz_known = True
            time_str = time_str[:tz_match.start()].strip()
            if raw_tz in ("Z", "UTC", "GMT"):
                tz_suffix = "+00:00"
            elif raw_tz == "IST":
                tz_suffix = "+05:30"
            elif raw_tz == "EST":
                tz_suffix = "-05:00"
            elif raw_tz == "PST":
                tz_suffix = "-08:00"
            elif ":" in raw_tz:
                tz_suffix = raw_tz
            else:
                tz_suffix = f"{raw_tz[:3]}:{raw_tz[3:]}"

        has_seconds = (time_str.count(":") == 2)
        try:
            if has_am_pm:
                fmt = "%I:%M:%S %p" if has_seconds else "%I:%M %p"
                t_obj = datetime.strptime(time_str.upper(), fmt)
            else:
                fmt = "%H:%M:%S" if has_seconds else "%H:%M"
                t_obj = datetime.strptime(time_str, fmt)

            dt = datetime(year, month, day, t_obj.hour, t_obj.minute, t_obj.second)
            return f"{dt.isoformat()}{tz_suffix}", is_ambiguous or not tz_known
        except Exception:
            return None, True

    def _determine_date_order(self, lines: list[str]) -> tuple[bool, bool]:
        """
        Scans all message lines in the file to determine if DD/MM or MM/DD is used.
        Returns (is_day_first, is_globally_ambiguous).
        """
        saw_ambiguous = False
        for line in lines:
            m = self.ANDROID_PATTERN.match(line) or self.IOS_PATTERN.match(line)
            if m:
                d_str = m.group(1).replace(".", "/").replace("-", "/")
                parts = [int(p) for p in d_str.split("/") if p.isdigit()]
                if len(parts) >= 2:
                    p1, p2 = parts[0], parts[1]
                    if p1 >= 1000:
                        return False, False  # ISO YYYY-MM-DD is never ambiguous
                    if p1 > 12:
                        return True, False  # Definitely DD/MM
                    if p2 > 12:
                        return False, False # Definitely MM/DD
                    if p1 != p2:
                        saw_ambiguous = True
        return True, saw_ambiguous

    def _is_system_without_sender(self, rest: str) -> tuple[bool, str | None, str]:
        """
        Separates 'Sender: Message' from system notices accurately.
        Never treats a normal user message containing words like 'left' or 'added' as system.
        """
        if rest.startswith("Messages and calls are end-to-end encrypted"):
            return True, None, rest.strip()

        colon_idx = rest.find(": ")
        if colon_idx == -1:
            # Handle edge case where message ends with colon like "Sender:"
            if rest.endswith(":") and not any(sm in rest for sm in self.SYSTEM_MARKERS):
                return False, rest[:-1].strip(), ""
            return True, None, rest.strip()

        before_colon = rest[:colon_idx]
        # If system verb appears BEFORE the colon (e.g. 'Alice changed subject to "X: Y"'), it's a system notice
        if any(sm in before_colon for sm in self.SYSTEM_MARKERS):
            return True, None, rest.strip()

        sender = before_colon.strip()
        content = rest[colon_idx + 2:].strip()
        return False, sender, content

    def parse(self, file_path: Path, **kwargs) -> ParserResult:
        """Parses a WhatsApp export text file line by line."""
        if not file_path.exists():
            raise FileNotFoundError(f"WhatsApp file not found: {file_path}")

        try:
            with open(file_path, "r", encoding="utf-8-sig") as f:
                raw_lines = f.readlines()
        except UnicodeDecodeError:
            with open(file_path, "r", encoding="latin-1") as f:
                raw_lines = f.readlines()

        total_lines = len(raw_lines)
        if total_lines == 0:
            return ParserResult(
                source_type="whatsapp",
                messages=[],
                total_lines=0,
                warnings=["File is empty."]
            )

        is_day_first, is_globally_ambiguous = self._determine_date_order(raw_lines)

        parsed_messages: list[ChatMessage] = []
        participants: set[str] = set()
        warnings: list[str] = []
        skipped_records = 0

        if is_globally_ambiguous:
            warnings.append(
                "Date format (DD/MM vs MM/DD) is globally ambiguous because no day > 12 appears in the file; defaulted to DD/MM."
            )

        current_msg: dict | None = None

        def finalize_current():
            nonlocal current_msg
            if not current_msg:
                return

            text = current_msg["content"].strip()
            sender = current_msg["sender"]
            is_system = current_msg["is_system"]
            is_media = False
            is_deleted = False
            is_edited = False
            message_type = "system" if is_system else "text"

            reply_to_ref: str | None = None
            extra_meta: dict = {
                "is_ambiguous_date": current_msg["is_ambiguous"],
                "timezone_known": current_msg.get("timezone_known", False),
            }

            rx_match = self.EXPLICIT_REACTION_RE.match(text)
            if rx_match:
                is_system = False
                message_type = "reaction"
                r_user, r_emoji, r_target = rx_match.groups()
                sender = sender or r_user.strip()
                extra_meta["reaction_event"] = {
                    "reacting_user": r_user.strip(),
                    "emoji": r_emoji.strip(),
                    "target_excerpt": r_target.strip(),
                }
                participants.add(r_user.strip())

            if not is_system:

                # Explicit reply / quoted reference prefix only
                rp_match = self.EXPLICIT_REPLY_PREFIX_RE.match(text)
                if rp_match:
                    g_sender1, g_quote1, g_body1, g_sender2, g_quote2, g_body2 = rp_match.groups()
                    quoted_sender = (g_sender1 or g_sender2 or "").strip() or None
                    quoted_excerpt = (g_quote1 or g_quote2 or "").strip()
                    actual_body = (g_body1 or g_body2 or "").strip()
                    reply_to_ref = quoted_excerpt
                    extra_meta["explicit_reply_to"] = {
                        "quoted_sender": quoted_sender,
                        "quoted_excerpt": quoted_excerpt,
                    }
                    if actual_body:
                        text = actual_body

                if "<This message was edited>" in text:
                    is_edited = True
                    text = text.replace("<This message was edited>", "").strip()
                elif "This message was edited" in text and len(text) < 40:
                    is_edited = True

                if text in ["This message was deleted", "You deleted this message", "<This message was deleted>"]:
                    is_deleted = True
                    message_type = "deleted"
                elif (
                    text in ["<Media omitted>", "Media omitted", "<image omitted>", "<video omitted>", "<audio omitted>", "<sticker omitted>", "<document omitted>"]
                    or re.match(r"^(\[|<)(image|video|audio|sticker|document|media)\s+omitted(\]|>)$", text, re.IGNORECASE)
                ):
                    is_media = True
                    message_type = "media_omitted"

                if sender:
                    participants.add(sender)

            msg = ChatMessage(
                line_start=current_msg["line_start"],
                line_end=current_msg["line_end"],
                raw_timestamp=current_msg["raw_timestamp"],
                parsed_timestamp=current_msg["parsed_timestamp"],
                sender=sender,
                content=text,
                message_type=message_type,
                is_system=is_system,
                is_media=is_media,
                is_deleted=is_deleted,
                is_edited=is_edited,
                reply_to=reply_to_ref,
                metadata=extra_meta,
            )
            parsed_messages.append(msg)
            current_msg = None

        for idx, line_raw in enumerate(raw_lines, start=1):
            line = line_raw.rstrip("\r\n")

            m = self.ANDROID_PATTERN.match(line) or self.IOS_PATTERN.match(line)

            if m:
                finalize_current()

                date_str = m.group(1)
                time_str = m.group(2)
                rest = m.group(3)
                raw_ts = f"{date_str}, {time_str}"

                tz_known = bool(re.search(r"(?:Z|[+-]\d{2}:?\d{2}|UTC|IST|EST|PST|GMT)\s*$", time_str, re.IGNORECASE))
                parsed_ts, is_ambiguous = self._parse_timestamp(date_str, time_str, is_day_first)
                if parsed_ts is None:
                    warnings.append(f"Line {idx}: Failed to parse timestamp '{raw_ts}'.")

                is_sys, sender, content = self._is_system_without_sender(rest)

                current_msg = {
                    "line_start": idx,
                    "line_end": idx,
                    "raw_timestamp": raw_ts,
                    "parsed_timestamp": parsed_ts,
                    "sender": sender,
                    "content": content,
                    "is_system": is_sys,
                    "is_ambiguous": is_ambiguous,
                    "timezone_known": tz_known,
                }
            else:
                if current_msg:
                    current_msg["content"] += "\n" + line
                    current_msg["line_end"] = idx
                else:
                    skipped_records += 1
                    warnings.append(f"Line {idx} does not belong to a message header: '{line[:50]}'")

        finalize_current()

        valid_ts = [m.parsed_timestamp for m in parsed_messages if m.parsed_timestamp]
        start_date = min(valid_ts) if valid_ts else None
        end_date = max(valid_ts) if valid_ts else None

        return ParserResult(
            source_type="whatsapp",
            messages=parsed_messages,
            blocks=[],
            total_lines=total_lines,
            participants=sorted(list(participants)),
            date_range_start=start_date,
            date_range_end=end_date,
            warnings=warnings,
            skipped_records=skipped_records
        )
