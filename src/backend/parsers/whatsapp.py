import re
from pathlib import Path
from datetime import datetime
from src.backend.parsers.base import BaseParser
from src.backend.models.message import ChatMessage, ParserResult

class WhatsAppParser(BaseParser):
    """
    Universal WhatsApp export parser supporting iOS and Android exports,
    12-hour/24-hour time formats, multiline continuation, system notices,
    deleted/edited markers, and omitted media.
    """

    # Android patterns (with dash separator):
    # e.g.: 03/10/26, 9:14 PM - Sender: Message
    # or:   03/10/2026, 21:14 - Sender: Message
    # or:   03/10/26, 9:14 pm - System Message
    ANDROID_PATTERN = re.compile(
        r"^(\d{1,2}[/\.-]\d{1,2}[/\.-]\d{2,4}),?\s+(\d{1,2}:\d{2}(?::\d{2})?(?:\s?[aApP][mM])?)\s+-\s+(.*)$"
    )

    # iOS patterns (with square brackets):
    # e.g.: [03/10/26, 9:14:15 PM] Sender: Message
    # or:   [03/10/2026, 21:14:15] Sender: Message
    IOS_PATTERN = re.compile(
        r"^\[(\d{1,2}[/\.-]\d{1,2}[/\.-]\d{2,4}),?\s+(\d{1,2}:\d{2}(?::\d{2})?(?:\s?[aApP][mM])?)\]\s+(.*)$"
    )

    # System notice markers
    SYSTEM_MARKERS = [
        "Messages and calls are end-to-end encrypted",
        "created group",
        "added you",
        "added ",
        "left",
        "removed",
        "changed the subject",
        "changed the group",
        "security code changed",
    ]

    def _parse_timestamp(self, date_str: str, time_str: str, is_day_first: bool = True) -> tuple[str | None, bool]:
        """
        Parses date and time strings into ISO 8601 format.
        Returns (iso_string, is_ambiguous).
        """
        date_str = date_str.replace(".", "/").replace("-", "/")
        time_str = time_str.strip()

        # Check if 12-hour or 24-hour
        has_am_pm = bool(re.search(r"[aApP][mM]", time_str))
        
        # Normalize time spacing (e.g. "9:14PM" -> "9:14 PM")
        time_str = re.sub(r"([aApP][mM])", r" \1", time_str).strip()
        time_str = re.sub(r"\s+", " ", time_str)

        date_parts = [int(p) for p in date_str.split("/") if p.isdigit()]
        if len(date_parts) != 3:
            return None, True

        p1, p2, year = date_parts
        if year < 100:
            year += 2000

        is_ambiguous = (p1 <= 12 and p2 <= 12 and p1 != p2)

        if is_day_first:
            day, month = p1, p2
        else:
            month, day = p1, p2

        # Basic range validation
        if not (1 <= month <= 12 and 1 <= day <= 31):
            # Try swapping if invalid
            day, month = month, day
            if not (1 <= month <= 12 and 1 <= day <= 31):
                return None, True

        # Parse time parts
        try:
            if has_am_pm:
                t_obj = datetime.strptime(time_str.upper(), "%I:%M %p" if ":" in time_str and len(time_str.split(":")[1].split()[0]) == 2 and not ":" in time_str.split(":")[1] else ("%I:%M:%S %p" if time_str.count(":") == 2 else "%I:%M %p"))
            else:
                t_obj = datetime.strptime(time_str, "%H:%M:%S" if time_str.count(":") == 2 else "%H:%M")
            
            dt = datetime(year, month, day, t_obj.hour, t_obj.minute, t_obj.second)
            return dt.isoformat(), is_ambiguous
        except Exception:
            return None, True

    def _determine_date_order(self, lines: list[str]) -> bool:
        """
        Scans all message lines in the file to determine if DD/MM or MM/DD is used.
        If any number > 12 appears in first position, it must be DD/MM.
        """
        for line in lines:
            m = self.ANDROID_PATTERN.match(line) or self.IOS_PATTERN.match(line)
            if m:
                d_str = m.group(1).replace(".", "/").replace("-", "/")
                parts = [int(p) for p in d_str.split("/") if p.isdigit()]
                if len(parts) >= 2:
                    p1, p2 = parts[0], parts[1]
                    if p1 > 12:
                        return True  # Definitely DD/MM
                    if p2 > 12:
                        return False # Definitely MM/DD
        return True  # Default to DD/MM (most common in WhatsApp exports)

    def parse(self, file_path: Path, **kwargs) -> ParserResult:
        """Parses a WhatsApp export text file line by line."""
        if not file_path.exists():
            raise FileNotFoundError(f"WhatsApp file not found: {file_path}")

        # Read file with UTF-8 encoding (supporting BOM)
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

        is_day_first = self._determine_date_order(raw_lines)
        
        parsed_messages: list[ChatMessage] = []
        participants: set[str] = set()
        warnings: list[str] = []
        skipped_records = 0

        current_msg: dict | None = None

        def finalize_current():
            nonlocal current_msg
            if not current_msg:
                return

            text = current_msg["content"].strip()
            sender = current_msg["sender"]
            is_system = False
            is_media = False
            is_deleted = False
            is_edited = False
            message_type = "text"

            # Check if edited tag is present
            if "<This message was edited>" in text:
                is_edited = True
                text = text.replace("<This message was edited>", "").strip()
            elif "This message was edited" in text and len(text) < 40:
                is_edited = True

            # Check if deleted
            if text in ["This message was deleted", "You deleted this message", "<This message was deleted>"]:
                is_deleted = True
                message_type = "deleted"

            # Check if media omitted (support both <media omitted> and [image omitted] iOS styles)
            elif (
                text in ["<Media omitted>", "Media omitted", "<image omitted>", "<video omitted>", "<audio omitted>", "<sticker omitted>", "<document omitted>"]
                or re.match(r"^(\[|<)(image|video|audio|sticker|document|media)\s+omitted(\]|>)$", text, re.IGNORECASE)
            ):
                is_media = True
                message_type = "media_omitted"

            # Check if system message
            elif not sender or any(m in text for m in self.SYSTEM_MARKERS):
                is_system = True
                message_type = "system"
                sender = None

            if sender and not is_system:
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
                metadata={"is_ambiguous_date": current_msg["is_ambiguous"]}
            )
            parsed_messages.append(msg)
            current_msg = None

        for idx, line_raw in enumerate(raw_lines, start=1):
            line = line_raw.rstrip("\r\n")

            # Try matching Android pattern
            m = self.ANDROID_PATTERN.match(line)
            if not m:
                # Try matching iOS pattern
                m = self.IOS_PATTERN.match(line)

            if m:
                # Line is a new message header!
                finalize_current()

                date_str = m.group(1)
                time_str = m.group(2)
                rest = m.group(3)
                raw_ts = f"{date_str}, {time_str}"

                parsed_ts, is_ambiguous = self._parse_timestamp(date_str, time_str, is_day_first)

                # Check if rest has "Sender: Message"
                # Beware of system messages like "Aarav created group..." where there is no colon
                colon_idx = rest.find(":")
                
                # Check if it's a real sender colon or a system message
                # System messages might have colons e.g. "Security code changed: ..." or none
                is_sys_candidate = any(sm in rest for sm in self.SYSTEM_MARKERS)
                
                if colon_idx != -1 and not is_sys_candidate:
                    sender = rest[:colon_idx].strip()
                    content = rest[colon_idx + 1:].strip()
                else:
                    sender = None
                    content = rest.strip()

                current_msg = {
                    "line_start": idx,
                    "line_end": idx,
                    "raw_timestamp": raw_ts,
                    "parsed_timestamp": parsed_ts,
                    "sender": sender,
                    "content": content,
                    "is_ambiguous": is_ambiguous
                }
            else:
                # Multiline continuation
                if current_msg:
                    current_msg["content"] += "\n" + line
                    current_msg["line_end"] = idx
                else:
                    # Line before any header
                    skipped_records += 1
                    warnings.append(f"Line {idx} does not belong to a message header: '{line[:50]}'")

        finalize_current()

        # Determine date range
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
