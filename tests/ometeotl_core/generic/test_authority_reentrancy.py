"""Reentrancy of AuthorityCommandHandler.

A custom command handler runs while the authority lock is held. Reading the
audit log or closing the handler from inside it must not deadlock, and a
nested ``submit`` is rejected instead of running in the middle of the
enclosing command.
"""

import threading

import pytest

from ometeotl_core.generic.authority import (
    AuthorityCommandHandler,
    CommandEnvelope,
)
from ometeotl_core.model.actors import Actor
from ometeotl_core.model.spaces import Space
from ometeotl_core.model.world import World


def _submit_with_timeout(handler, command, timeout=5.0):
    """Submit on a worker thread so that a deadlock fails instead of hanging."""
    outcome = {}

    def run():
        outcome["result"] = handler.submit(command)

    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    worker.join(timeout)
    assert not worker.is_alive(), "submit deadlocked"
    return outcome["result"]


def _reentrant_world(world_id):
    world = World(id=world_id)
    world.register_object(Actor(id="actor-re"))
    return world


def test_custom_handler_can_read_the_audit_log():
    """Reading audit_log from inside a handler no longer deadlocks."""
    seen = {}

    def audit_reading_handler(_command, _world, _authority_token):
        seen["entries"] = [entry.command_id for entry in handler.audit_log]
        return {}

    world = _reentrant_world("world-re-1")
    handler = AuthorityCommandHandler(
        world, custom_command_handlers={"inspect": audit_reading_handler}
    )
    try:
        first = _submit_with_timeout(
            handler,
            CommandEnvelope("re-1", "actor-re", "inspect", sequence=1, payload={}),
        )
        second = _submit_with_timeout(
            handler,
            CommandEnvelope("re-2", "actor-re", "inspect", sequence=2, payload={}),
        )
    finally:
        handler.close()

    assert first.accepted and second.accepted
    assert seen["entries"] == ["re-1"]


def test_nested_submit_from_a_handler_is_rejected_not_deadlocked():
    """A nested command is refused with a reason; the outer one still runs."""
    nested = {}

    def chaining_handler(_command, _world, _authority_token):
        nested["result"] = handler.submit(
            CommandEnvelope(
                "re-nested",
                "actor-re",
                "add_space",
                sequence=2,
                payload={"space": Space(id="nested-space").to_dict()},
            )
        )
        return {"chained": True}

    world = _reentrant_world("world-re-2")
    handler = AuthorityCommandHandler(
        world, custom_command_handlers={"chain": chaining_handler}
    )
    try:
        outer = _submit_with_timeout(
            handler,
            CommandEnvelope("re-outer", "actor-re", "chain", sequence=1, payload={}),
        )
        audit = [(e.command_id, e.accepted, e.reason) for e in handler.audit_log]
        # The nested id and sequence were not consumed: they can be sent now.
        later = _submit_with_timeout(
            handler,
            CommandEnvelope(
                "re-nested",
                "actor-re",
                "add_space",
                sequence=2,
                payload={"space": Space(id="nested-space").to_dict()},
            ),
        )
    finally:
        handler.close()

    assert outer.accepted is True
    assert outer.applied == {"chained": True}
    assert nested["result"].accepted is False
    assert nested["result"].reason == "Nested submit from inside a command handler"
    assert audit == [
        ("re-nested", False, "Nested submit from inside a command handler"),
        ("re-outer", True, "accepted"),
    ]
    assert later.accepted is True
    assert world.get_space("nested-space") is not None


def test_handler_flag_is_cleared_when_a_handler_raises():
    """An exception escaping a handler must not leave submit refusing everything."""

    def failing_handler(_command, _world, _authority_token):
        raise RuntimeError("handler bug")

    world = _reentrant_world("world-re-3")
    handler = AuthorityCommandHandler(
        world, custom_command_handlers={"fail": failing_handler}
    )
    try:
        with pytest.raises(RuntimeError, match="handler bug"):
            handler.submit(
                CommandEnvelope("re-f1", "actor-re", "fail", sequence=1, payload={})
            )
        after = _submit_with_timeout(
            handler,
            CommandEnvelope(
                "re-f2",
                "actor-re",
                "add_space",
                sequence=2,
                payload={"space": Space(id="after-failure").to_dict()},
            ),
        )
    finally:
        handler.close()

    assert after.accepted is True


def test_custom_handler_can_close_the_authority():
    """close() from inside a handler ends the session after that command."""

    def closing_handler(_command, _world, _authority_token):
        handler.close()
        return {"closed": True}

    world = _reentrant_world("world-re-4")
    handler = AuthorityCommandHandler(
        world, custom_command_handlers={"shutdown": closing_handler}
    )
    result = _submit_with_timeout(
        handler,
        CommandEnvelope("re-c1", "actor-re", "shutdown", sequence=1, payload={}),
    )
    after = _submit_with_timeout(
        handler,
        CommandEnvelope("re-c2", "actor-re", "shutdown", sequence=2, payload={}),
    )

    assert result.accepted is True
    assert after.accepted is False
    assert after.reason == "Command handler is closed"
    world.add_space(Space(id="direct-after-close"))
