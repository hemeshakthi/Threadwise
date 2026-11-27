import pytest
from pathlib import Path
from src.backend.parsers.whatsapp import WhatsAppParser

def test_parse_sample_chat():
    sample_path = Path("data/team_chat.txt")
    parser = WhatsAppParser()
    result = parser.parse(sample_path)

    assert result.source_type == "whatsapp"
    assert result.total_lines == 107
    assert len(result.messages) == 102
    assert result.participants == ["Aarav", "Kabir", "Meera", "Priya", "Rohan"]
    assert result.date_range_start == "2026-10-03T21:14:00"
    assert result.date_range_end == "2026-11-12T20:13:00"
    assert len(result.warnings) == 0

    # Verify multiline message (lines 17-22)
    multiline = [m for m in result.messages if m.line_start == 17]
    assert len(multiline) == 1
    assert multiline[0].line_end == 22
    assert multiline[0].sender == "Aarav"
    assert "Rohan - auth" in multiline[0].content
    assert "Main - deployment" in multiline[0].content

    # Verify media omitted messages
    media_lines = [m.line_start for m in result.messages if m.is_media]
    assert media_lines == [29, 46, 61, 104]
    for m in result.messages:
        if m.line_start in [29, 46, 61, 104]:
            assert m.message_type == "media_omitted"

    # Verify deleted message
    deleted = [m for m in result.messages if m.is_deleted]
    assert len(deleted) == 1
    assert deleted[0].line_start == 47
    assert deleted[0].message_type == "deleted"

    # Verify edited message
    edited = [m for m in result.messages if m.is_edited]
    assert len(edited) == 1
    assert edited[0].line_start == 41

    # Verify system messages (no sender)
    sys_msgs = [m for m in result.messages if m.is_system]
    assert len(sys_msgs) >= 3
    for sm in sys_msgs:
        assert sm.sender is None
        assert sm.message_type == "system"

def test_parse_ios_bracket_format(tmp_path):
    ios_file = tmp_path / "ios_chat.txt"
    ios_file.write_text(
        "[15/10/26, 2:30:00 PM] Alice: Hey everyone!\n"
        "[15/10/26, 2:31:00 PM] Bob: Hi Alice.\n"
        "[15/10/26, 2:32:00 PM] Alice: Multiline test\nwith second line\n"
        "[15/10/26, 2:35:00 PM] Charlie: [image omitted]\n",
        encoding="utf-8"
    )

    parser = WhatsAppParser()
    result = parser.parse(ios_file)

    assert len(result.messages) == 4
    assert result.participants == ["Alice", "Bob", "Charlie"]
    assert result.messages[0].parsed_timestamp == "2026-10-15T14:30:00"
    assert result.messages[2].line_start == 3
    assert result.messages[2].line_end == 4
    assert "with second line" in result.messages[2].content
    assert result.messages[3].is_media
    assert result.messages[3].parsed_timestamp == "2026-10-15T14:35:00"

def test_parse_24_hour_format(tmp_path):
    chat_file = tmp_path / "chat_24h.txt"
    chat_file.write_text(
        "20/11/26, 18:45 - Dave: Starting evening standup\n"
        "20/11/26, 18:46 - Elena: Present\n",
        encoding="utf-8"
    )

    parser = WhatsAppParser()
    result = parser.parse(chat_file)

    assert len(result.messages) == 2
    assert result.participants == ["Dave", "Elena"]
    assert result.messages[0].parsed_timestamp == "2026-11-20T18:45:00"

def test_unparseable_lines_warning(tmp_path):
    chat_file = tmp_path / "chat_warn.txt"
    chat_file.write_text(
        "Garbage header before any timestamp\n"
        "25/11/26, 10:00 AM - Alex: Real message\n",
        encoding="utf-8"
    )

    parser = WhatsAppParser()
    result = parser.parse(chat_file)

    assert len(result.messages) == 1
    assert result.skipped_records == 1
    assert len(result.warnings) == 1
    assert "Line 1 does not belong to a message header" in result.warnings[0]

def test_ambiguous_date_warning(tmp_path):
    chat_file = tmp_path / "ambig.txt"
    chat_file.write_text(
        "03/10/26, 9:00 AM - Sam: Could be Oct 3 or Mar 10\n"
        "05/11/26, 10:00 AM - Taylor: Could be Nov 5 or May 11\n",
        encoding="utf-8"
    )
    parser = WhatsAppParser()
    result = parser.parse(chat_file)

    assert len(result.messages) == 2
    assert any("globally ambiguous" in w for w in result.warnings)
    assert result.messages[0].metadata["is_ambiguous_date"] is True

def test_user_message_containing_system_keywords_and_unicode(tmp_path):
    chat_file = tmp_path / "unicode_chat.txt"
    chat_file.write_text(
        "25/11/25, 11:00 AM - José García 🚀: I left the schema doc and added you to GitHub.\n"
        "25/11/25, 11:05 AM - अनन्या: ठीक है, main check karti hoon!\n"
        "25/11/25, 11:06 AM - José García 🚀 created group \"Project 🚀: Phase 1\"\n",
        encoding="utf-8"
    )
    parser = WhatsAppParser()
    result = parser.parse(chat_file)

    assert len(result.messages) == 3
    assert result.messages[0].is_system is False
    assert result.messages[0].sender == "José García 🚀"
    assert "left the schema doc" in result.messages[0].content

    assert result.messages[1].is_system is False
    assert result.messages[1].sender == "अनन्या"
    assert "ठीक है" in result.messages[1].content

    assert result.messages[2].is_system is True
    assert result.messages[2].sender is None

def test_mm_dd_us_date_format(tmp_path):
    chat_file = tmp_path / "us_chat.txt"
    chat_file.write_text(
        "10/24/2025, 9:15 PM - Jordan: US date format test\n"
        "11/02/2025, 10:00 AM - Casey: Confirmed\n",
        encoding="utf-8"
    )
    parser = WhatsAppParser()
    result = parser.parse(chat_file)

    assert len(result.messages) == 2
    assert result.messages[0].parsed_timestamp == "2025-10-24T21:15:00"
    assert result.messages[1].parsed_timestamp == "2025-11-02T10:00:00"
    assert len(result.warnings) == 0
