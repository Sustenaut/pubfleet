"""Steps for the board's network: its calls go through an integrations Caller,
answered here by an integrations cassette."""

from __future__ import annotations

import json

import pytest
from integrations.calls import Caller
from integrations.transports import Cassette
from pytest_bdd import given, parsers, scenarios, then, when

from pubfleet.board.connectors.base import Network

scenarios("board_network.feature")


@pytest.fixture
def net():
    return {}


def _cassette(net, method, url, answer):
    net["cassette"] = Cassette({"responses": {f"{method} {url}": answer}}, mode="replay")


@given(parsers.parse('a cassette answering {method} "{url}" with {status:d} and {body}'))
def answering(net, method, url, status, body):
    _cassette(net, method, url, {"status": status, "json": json.loads(body)})


@given(parsers.parse('a cassette answering {method} "{url}" with no answer'))
def no_answer(net, method, url):
    _cassette(net, method, url, {"error": "connection refused"})


@when(parsers.parse('the board\'s network fetches "{url}"'))
def fetch(net, url):
    caller = Caller("Sustenaut/pubfleet", "pubfleet", transport=net["cassette"], sleep=lambda _: None)
    net["response"] = Network(caller).fetch(url, {"Accept": "application/json"})


@then(parsers.parse("the answer is {status:d} with {body}"))
def answer_is(net, status, body):
    assert net["response"].status == status, net["response"]
    assert net["response"].json() == json.loads(body)


@then(parsers.parse('the call was made as "{plugin}" "{operation}"'))
def made_as(net, plugin, operation):
    sent = net["cassette"].sent
    assert [(r.plugin, r.operation) for r in sent] == [(plugin, operation)], sent


@then(parsers.parse('there is no answer, and the note starts "{start}"'))
def no_answer_noted(net, start):
    assert net["response"].status is None and net["response"].error.startswith(start), net["response"]


@then("no call was made")
def no_call(net):
    assert net["cassette"].sent == []
