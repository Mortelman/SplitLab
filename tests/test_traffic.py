"""Offline checks for the traffic generator and its experiment boundaries."""

import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import Mock, call
from uuid import uuid4

from scripts.traffic import arguments, experiment, visit


class TrafficTests(unittest.TestCase):
    def setUp(self):
        self.eid = uuid4()
        self.page = {"project": "second-0", "path": "/control/"}
        self.project = {"id": "second-0", "path": "/control/", "experiments": []}
        self.active = {
            **self.project,
            "experiments": [{"id": str(self.eid), "stopped_at": None}],
        }
        self.author, self.guest = Mock(), Mock()

    def test_invalid_args(self):
        for option, value in [
            ("--visitors", "0"),
            ("--ctr-a", "-1"),
            ("--ctr-b", "101"),
            ("--rate", "nan"),
        ]:
            with (
                self.subTest(option=option),
                redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit),
            ):
                arguments([option, value])

    def test_selection_of_second_authors_custom_project(self):
        args = arguments(["--author", "second", "--experiment", str(self.eid)])
        self.assertEqual(args.author, "second")
        self.author.request.return_value = [
            self.project,
            {
                **self.active,
                "id": "coffee",
                "path": "/promo",
                "origin": "https://example.org",
            },
        ]
        self.guest.headers = {}
        with experiment(self.author, self.guest, args.experiment) as (page, eid):
            self.assertEqual(page, {"project": "coffee", "path": "/promo"})
            self.assertEqual(eid, str(self.eid))
            self.assertEqual(self.guest.headers["Origin"], "https://example.org")
        self.author.request.assert_called_once_with("/api/projects")

    def test_existing_experiment_is_never_stopped(self):
        self.author.request.return_value = [self.active]
        with experiment(self.author, self.guest, self.eid) as (_, eid):
            self.assertEqual(eid, str(self.eid))
        self.author.request.assert_called_once_with("/api/projects")
        self.guest.request.assert_not_called()

    def test_busy_or_wrong_experiment_refused(self):
        self.author.request.return_value = [self.active]
        for target in [None, uuid4()]:
            with (
                self.assertRaises(RuntimeError),
                experiment(self.author, self.guest, target),
            ):
                self.fail("Must not use an unrelated experiment")
        self.guest.request.assert_not_called()

    def test_interruption_stops_only_own_experiment(self):
        self.author.request.side_effect = [
            [self.project],
            {"id": str(self.eid)},
            {},
            [self.active],
            {},
        ]
        with (
            redirect_stdout(io.StringIO()),
            self.assertRaises(KeyboardInterrupt),
            experiment(self.author, self.guest, None),
        ):
            raise KeyboardInterrupt
        self.assertEqual(
            self.author.request.call_args, call(f"/api/experiments/{self.eid}/stop", {})
        )

    def test_variant_and_event_ids(self):
        ids = set()
        for variant in "AB":
            self.guest.reset_mock()
            self.guest.request.return_value = {
                "experiment_id": str(self.eid),
                "variant": variant,
            }
            _, clicked = visit(self.guest, self.page, str(self.eid), {"A": 0, "B": 1})
            self.assertEqual(clicked, variant == "B")
            config, *events = self.guest.request.call_args_list
            self.assertEqual(config.args[0], "/sdk/config")
            self.assertEqual(
                [c.args[1]["type"] for c in events],
                ["join", "click"] if clicked else ["join"],
            )
            for c in events:
                self.assertEqual(c.args[0], "/sdk/events")
                self.assertEqual(c.args[1]["visitor_id"], config.args[1]["visitor_id"])
                self.assertEqual(c.args[1]["variant"], variant)
                ids.add(c.args[1]["event_id"])
        self.assertEqual(len(ids), 3)

    def test_changed_assignment_stops_before_events(self):
        self.guest.request.return_value = {
            "experiment_id": str(uuid4()),
            "variant": "B",
        }
        with self.assertRaises(RuntimeError):
            visit(self.guest, self.page, str(self.eid), {"A": 0, "B": 1})
        self.assertEqual(self.guest.request.call_count, 1)
