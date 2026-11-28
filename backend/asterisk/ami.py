"""Minimal Asterisk Manager Interface client: one short connection per action, localhost only."""

import asyncio

from .. import config

HOST, USER = "127.0.0.1", "dialdeck"


class AMIError(Exception):
    pass


async def _read_message(reader: asyncio.StreamReader) -> dict[str, str]:
    msg: dict[str, str] = {}
    while True:
        line = (await reader.readline()).decode(errors="replace")
        if line == "":
            raise AMIError("connection closed")
        line = line.rstrip("\r\n")
        if line == "":
            if msg:
                return msg
            continue
        key, _, value = line.partition(":")
        # Keep the FIRST value of a duplicate header: values we don't control (e.g. caller name) must
        # never be able to override the headers the dialplan wrote before them.
        msg.setdefault(key.strip(), value.strip())


def _encode(fields: dict[str, str]) -> bytes:
    return ("".join(f"{k}: {v}\r\n" for k, v in fields.items()) + "\r\n").encode()


async def action(secret: str, name: str, event: str, timeout: float = 5) -> list[dict[str, str]]:
    """Send an action that returns an event list; collect events named `event`."""

    async def run() -> list[dict[str, str]]:
        reader, writer = await asyncio.open_connection(HOST, config.ASTERISK_AMI_PORT)
        try:
            await reader.readline()  # banner
            writer.write(_encode({"Action": "Login", "Username": USER, "Secret": secret, "Events": "off"}))
            login = await _read_message(reader)
            if login.get("Response") != "Success":
                raise AMIError(login.get("Message", "login failed"))
            writer.write(_encode({"Action": name, "ActionID": "dd1"}))
            events: list[dict[str, str]] = []
            while True:
                msg = await _read_message(reader)
                if msg.get("ActionID") != "dd1":
                    continue
                if msg.get("Response") == "Error":
                    # "No ... found" style replies mean an empty list
                    return []
                if msg.get("Event") == event:
                    events.append(msg)
                if msg.get("EventList") == "Complete":
                    return events
        finally:
            writer.write(_encode({"Action": "Logoff"}))
            writer.close()

    return await asyncio.wait_for(run(), timeout)


async def command(secret: str, fields: dict[str, str], timeout: float = 5) -> dict[str, str]:
    """Send one action and return its Response message (e.g. Hangup)."""

    async def run() -> dict[str, str]:
        reader, writer = await asyncio.open_connection(HOST, config.ASTERISK_AMI_PORT)
        try:
            await reader.readline()  # banner
            writer.write(_encode({"Action": "Login", "Username": USER, "Secret": secret, "Events": "off"}))
            login = await _read_message(reader)
            if login.get("Response") != "Success":
                raise AMIError(login.get("Message", "login failed"))
            writer.write(_encode({**fields, "ActionID": "dd2"}))
            while True:
                msg = await _read_message(reader)
                if msg.get("ActionID") == "dd2" and "Response" in msg:
                    return msg
        finally:
            writer.write(_encode({"Action": "Logoff"}))
            writer.close()

    return await asyncio.wait_for(run(), timeout)


async def events(secret: str):
    """Yield AMI events (user + call classes: UserEvent and MessageWaiting) from a persistent connection until it drops."""
    reader, writer = await asyncio.open_connection(HOST, config.ASTERISK_AMI_PORT)
    try:
        await reader.readline()  # banner
        writer.write(_encode({"Action": "Login", "Username": USER, "Secret": secret, "Events": "user,call"}))
        login = await _read_message(reader)
        if login.get("Response") != "Success":
            raise AMIError(login.get("Message", "login failed"))
        while True:
            msg = await _read_message(reader)
            if "Event" in msg:
                yield msg
    finally:
        writer.close()
