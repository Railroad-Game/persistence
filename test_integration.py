from pathlib import Path
from datetime import datetime, timezone
import pytest
import tempfile

import main as railroad


class DummyOperation:
    def __init__(self, id, kind, params):
        self.id = id
        self.kind = kind
        self.params = params


@pytest.fixture(autouse=True)
def override_globals(tmp_path, monkeypatch):
    """
    Override globals so that the tests use a temporary directory and a fixed session.
    """

    monkeypatch.setattr(railroad, "DEFAULT_DATA_DIR", tmp_path)
    tmp_path.mkdir(exist_ok=True)
    monkeypatch.setattr(railroad, "SESSION_ID", 12345)
    monkeypatch.setattr(railroad, "SESSION_CACHE", None)
    monkeypatch.setattr(railroad, "FILE_FORMAT", "json")


def test_serialize_deserialize():
    """
    Verify that a Session can be serialized and then deserialized correctly.
    """
    op = railroad.Op(
        kind="test_kind", params=["a", "b"], created_at="2025-03-22T12:00:00Z"
    )
    player = railroad.Player(id="player1", operations=[op])
    session = railroad.Session(session=12345, players=[player])
    railroad.FILE_FORMAT = "json"
    serialized = railroad._serialize_data(session)
    deserialized = railroad._deserialize_data(serialized)
    assert deserialized.session == session.session
    assert len(deserialized.players) == 1
    assert deserialized.players[0].id == player.id
    assert deserialized.players[0].operations[0].kind == op.kind
    railroad.FILE_FORMAT = "msgpack"
    serialized = railroad._serialize_data(session)
    deserialized = railroad._deserialize_data(serialized)
    assert deserialized.session == session.session
    assert len(deserialized.players) == 1
    assert deserialized.players[0].id == player.id
    assert deserialized.players[0].operations[0].kind == op.kind


@pytest.mark.asyncio
async def test_init_flush_session(tmp_path, monkeypatch):
    """
    Test that initializing a new session creates a default Session and that
    flushing writes the session data to the file.
    """

    monkeypatch.setattr(railroad, "DEFAULT_DATA_DIR", tmp_path)
    railroad.FILE_FORMAT = "json"
    railroad.SESSION_ID = 12345

    file_path = railroad.get_file_path()

    if file_path.exists():
        file_path.unlink()

    await railroad.init_session()
    assert railroad.SESSION_CACHE is not None
    assert railroad.SESSION_CACHE.session == 12345

    railroad.SESSION_CACHE.players.append(
        railroad.Player(
            id="test_player",
            operations=[
                railroad.Op(
                    kind="op_test",
                    params=["1", "2"],
                    created_at=datetime.now(timezone.utc).strftime(
                        "%Y-%m-%dT%H:%M:%SZ"
                    ),
                )
            ],
        )
    )
    await railroad.flush_session()

    async with railroad.async_open(file_path, "rb") as f:
        content = await f.read()
    session_from_file = railroad._deserialize_data(content)
    assert session_from_file.session == 12345
    assert len(session_from_file.players) == 1
    assert session_from_file.players[0].id == "test_player"


@pytest.mark.asyncio
async def test_write_file(tmp_path, monkeypatch):
    """
    Test that write_file properly updates the session cache and writes it to file.
    """
    monkeypatch.setattr(railroad, "DEFAULT_DATA_DIR", tmp_path)
    railroad.FILE_FORMAT = "json"
    railroad.SESSION_ID = 12345

    file_path = railroad.get_file_path()

    railroad.SESSION_CACHE = None

    dummy_op = DummyOperation(
        id="dummy_player", kind="dummy_kind", params=["param1", "param2"]
    )

    await railroad.write_file(("A valid message", dummy_op))

    assert railroad.SESSION_CACHE is not None
    players = railroad.SESSION_CACHE.players
    dummy_player = next((p for p in players if p.id == "dummy_player"), None)
    assert dummy_player is not None
    assert len(dummy_player.operations) == 1
    op = dummy_player.operations[0]
    assert op.kind == "dummy_kind"
    assert op.params == ["param1", "param2"]

    assert file_path.exists()
    async with railroad.async_open(file_path, "rb") as f:
        content = await f.read()
    session_from_file = railroad._deserialize_data(content)
    dummy_player_from_file = next(
        (p for p in session_from_file.players if p.id == "dummy_player"), None
    )
    assert dummy_player_from_file is not None
    assert len(dummy_player_from_file.operations) == 1


def test_get_file_path(tmp_path, monkeypatch):
    """
    Verify that get_file_path returns the expected file path given the globals.
    """
    monkeypatch.setattr(railroad, "DEFAULT_DATA_DIR", tmp_path)
    railroad.SESSION_ID = 67890
    railroad.FILE_FORMAT = "msgpack"
    file_path = railroad.get_file_path()
    expected = tmp_path / f"session_{67890}.msgpack"
    assert file_path == expected


def test_parse_args(monkeypatch):
    """
    Test that parse_args returns default values when no arguments are provided.
    """
    test_args = ["prog"]
    monkeypatch.setattr("sys.argv", test_args)
    args = railroad.parse_args()
    assert args.path == str(railroad.DEFAULT_DATA_DIR)
    assert args.file_format == railroad.FILE_FORMAT
    assert args.session == str(railroad.SESSION_ID)


def test_main(monkeypatch, capsys):
    """
    Test main() by substituting a dummy ReflectorManager so that run() finishes immediately.
    """

    class DummyReflectorManager:
        def __init__(self, should_validate_messages, callback):
            self.should_validate_messages = should_validate_messages
            self.callback = callback

        async def run(self):
            return

    monkeypatch.setattr(railroad, "ReflectorManager", DummyReflectorManager)

    temp_dir = Path(tempfile.mkdtemp())
    test_args = [
        "prog",
        "--path",
        str(temp_dir),
        "--file-format",
        "json",
        "--session",
        "11111",
    ]
    monkeypatch.setattr("sys.argv", test_args)

    railroad.main()

    captured = capsys.readouterr().out

    assert "Session #" in captured
    assert "Path" in captured
    assert "Format" in captured
