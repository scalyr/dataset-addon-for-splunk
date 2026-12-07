# -*- coding: utf-8 -*-
# Credential lookup must work with both storage formats:
#   * older splunktaucclib/solnlib: one storage/passwords entry named "<account>"
#   * newer ones: secrets over ~255 chars are split into
#     "<account>``splunk_cred_sep``<n>" chunks plus an end-marker entry
import json
import logging
from types import SimpleNamespace

import pytest
from dataset_common import (
    APP_NAME,
    CONF_NAME,
    CRED_CHUNK_SEPARATOR,
    CRED_END_MARKER,
    get_account_credentials,
    get_token,
)

REALM = "__REST_CREDENTIAL__#{}#configs/conf-{}_account".format(APP_NAME, CONF_NAME)
LOGGER = logging.getLogger("test")

CREDS = {
    "authn_token_part_one": "A" * 300,
    "authn_token_part_two": "B" * 40,
    "dataset_log_read_access_key": "read-key",
    "dataset_log_write_access_key": "write-key",
}


def entry(username, password, realm=REALM):
    return SimpleNamespace(
        realm=realm, username=username, content={"clear_password": password}
    )


def owner(entries):
    return SimpleNamespace(service=SimpleNamespace(storage_passwords=entries))


def chunked(account, creds, size=100):
    text = json.dumps(creds)
    parts = [text[i : i + size] for i in range(0, len(text), size)]
    entries = [
        entry("{}{}{}".format(account, CRED_CHUNK_SEPARATOR, i), part)
        for i, part in enumerate(parts)
    ]
    end = "{}{}{}".format(account, CRED_CHUNK_SEPARATOR, len(parts))
    entries.append(entry(end, CRED_END_MARKER))
    return entries


def test_legacy_single_entry():
    o = owner([entry("sdl", json.dumps(CREDS))])
    assert get_account_credentials(o, "sdl") == CREDS


def test_chunked_entries_are_joined_in_index_order():
    entries = chunked("sdl", CREDS)
    assert len(entries) > 3, "test data should produce several chunks"
    o = owner(list(reversed(entries)))  # storage order is not guaranteed
    assert get_account_credentials(o, "sdl") == CREDS


def test_end_marker_is_not_part_of_secret():
    o = owner(chunked("sdl", CREDS))
    # would raise json.JSONDecodeError if the marker were appended
    assert get_account_credentials(o, "sdl")["dataset_log_read_access_key"] == (
        "read-key"
    )


def test_account_name_must_match_exactly_not_by_prefix():
    other = dict(CREDS, dataset_log_read_access_key="other-key")
    o = owner(chunked("sdl2", other) + chunked("sdl", CREDS))
    assert get_account_credentials(o, "sdl")["dataset_log_read_access_key"] == (
        "read-key"
    )
    assert get_account_credentials(o, "sdl2")["dataset_log_read_access_key"] == (
        "other-key"
    )


def test_account_name_match_is_case_insensitive():
    o = owner([entry("SDL", json.dumps(CREDS))])
    assert get_account_credentials(o, "sdl") == CREDS


def test_entries_from_other_realms_are_ignored():
    o = owner(
        [
            entry("sdl", json.dumps({"x": 1}), realm="some_other_app"),
            entry("sdl", json.dumps(CREDS)),
        ]
    )
    assert get_account_credentials(o, "sdl") == CREDS


def test_unknown_account_returns_none():
    o = owner([entry("sdl", json.dumps(CREDS))])
    assert get_account_credentials(o, "missing") is None


@pytest.mark.parametrize(
    "token_type, config_key, expected",
    [
        ("authn", "authn_token_part_one", "A" * 300),
        ("authn", "authn_token_part_two", "B" * 40),
        ("read", None, "read-key"),
        ("write", None, "write-key"),
    ],
)
def test_get_token_reads_chunked_credentials(token_type, config_key, expected):
    o = owner(chunked("sdl", CREDS))
    assert get_token(o, "sdl", token_type, LOGGER, config_key) == expected


def test_get_token_unknown_account_returns_none():
    o = owner(chunked("sdl", CREDS))
    assert get_token(o, "missing", "read", LOGGER) is None
