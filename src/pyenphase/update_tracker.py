"""Helper class for Envoy.update method."""

import logging
import time
from collections import deque
from contextvars import ContextVar, Token
from typing import Any

import aiohttp

from .const import (
    RetryElements,
)
from .exceptions import (
    EnvoyDeadlineExceeded,
)
from .updaters.base import EnvoyUpdater
from .utilities import (
    client_timeout_as_dict,
)

_LOGGER = logging.getLogger(__name__)


class EnvoyUpdateTracker:
    """
    Helper class for :py:meth:`~pyenphase.Envoy.update` method. It enables
    update to run in continue_update mode and collects the results of an update call.

    EnvoyUpdateTracker is a matching model to update, they have similar
    stages. Update drives EnvoyUpdateTracker with each step it takes by
    using the EnvoyUpdateTracker calls. These calls trigger EnvoyUpdateTracker
    to collect the data for the stage. EnvoyUpdateTracker does not raise errors,
    but has calls that update uses to evaluate if an error should be raised.
    EnvoyUpdateTracker does the evaluation of the continue_update state. The
    results of that evaluation may signal update to raise.

    Collects timing, error and progress information on an update call.
    Keeps results of last 60 calls and results of last 120 failed calls. These
    are available through :py:meth:`~pyenphase.Envoy.diagnostics` with
    the `update_history` and `update_failure_history` keys. The last call
    results are accessible using :py:meth:`~pyenphase.Envoy.last_update_result`.

    :param max_delay: value in seconds for max_delay setting.
    :param max_attempts: value for max_attempts setting.
    :param continue_update: continue_update mode on or off.
    :param limit_update_to_delay: limit_update_to_delay mode on or off.
        Only effective if continue_update is enabled.
    :param settings: retry policy settings as provided by :py:meth:`~pyenphase.Envoy.set_retry_policy`,
    :param last_result: caller dict where to store running result state,
    :param history: caller update history deque where to add result of update,
    :param failure_history: caller update failures history deque where to add result of failed update,
    """

    def __init__(
        self,
        max_delay: int | float,
        max_attempts: int,
        continue_update: bool,
        limit_update_to_delay: bool,
        settings: dict[str, Any],
        last_result: dict[str, Any],
        history: deque[dict[str, Any]],
        failure_history: deque[dict[str, Any]],
    ):
        self.update_result = last_result
        self._history = history
        self._failure_history = failure_history

        self.max_delay: int | float = max_delay
        self.max_attempts: int = max_attempts
        self.continue_update: bool = continue_update
        self.update_on_deadline: bool = limit_update_to_delay
        self.coverage: int = 0

        # start new results store
        self.update_result.update(
            {
                "success": False,
                "partial": False,
                "coverage": 0,
                "started": time.time(),
                "continue_update": continue_update,
                "updaters": {},
                "settings": settings,
            }
        )
        self.update_result["settings"].update(
            {
                RetryElements.TIMEOUT.value: client_timeout_as_dict(
                    settings[RetryElements.TIMEOUT]
                ),
                RetryElements.MAX_ATTEMPTS.value: max_attempts,
                RetryElements.MAX_DELAY.value: max_delay,
                RetryElements.CONTINUE_UPDATE.value: continue_update,
                RetryElements.LIMIT_UPDATE_TO_DELAY.value: limit_update_to_delay,
            }
        )
        # add new entry to update history buffer
        self._history.append(self.update_result)

        self.update_start: float = 0
        self.previous_done_at: float = 0
        self.dead_line: int | float = 0
        self.dead_lined: str = ""
        self.updaters_count = 0
        self.updaters_started = 0
        self.updaters_successful = 0
        self.updaters_timed_out = 0

        self._request_on_deadline: ContextVar[bool]
        self._token_on_deadline: Token[Any]
        self._request_deadline: ContextVar[float]
        self._token_deadline: Token[Any]
        self._request_max_delay: ContextVar[int | float]
        self._token_max_delay: Token[Any]
        self._request_max_attempts: ContextVar[int]
        self._token_max_attempts: Token[Any]
        self.track_updater: dict[str, Any] = {}
        self._updater: str = ""

        self.done_at: float = 0

        self.success: bool = False
        self.partial: bool = False
        self.all_timed_out: bool = False

    def updater_loop_prep(self, updaters: list[EnvoyUpdater]) -> None:
        """
        Prepare collection starting values. This
        parts executes after any Probe is done so
        count of updaters is established.

        """
        self.update_start = self.previous_done_at = time.monotonic()
        self.dead_line = self.max_delay + self.update_start
        self.updaters_count = len(updaters)
        # initial not-started for each updater
        self.update_result["updaters"].update(
            {
                type(updater).__name__: {
                    "status": "not-started",
                    "log": "not-started",
                }
                for updater in updaters
            }
        )

    def updater_start(
        self,
        updater: EnvoyUpdater,
        request_on_deadline: ContextVar[bool],
        request_deadline: ContextVar[float],
        request_max_delay: ContextVar[int | float],
        request_max_attempts: ContextVar[int],
    ) -> None:
        """
        Register updater as tracked one to be started, right before
        it's update is called. Will set contextVars used by
        :py:meth:`~pyenphase.Envoy.request` for overrides of the retry
        policy settings. See :any:`update_retry_policies_doc` documentation
        for details.

        :param updater: updater that will be called
        :param request_on_deadline: contextVar where to set request override
            for request_on_deadline
        :param request_deadline: contextVar where to set request override
            for request_deadline
        :param request_max_delay: contextVar where to set request override
            for max_delay
        :param request_max_attempts: contextVar where to set request override
            for max_attempts
        """
        self._updater = type(updater).__name__
        self._request_on_deadline = request_on_deadline
        self._request_deadline = request_deadline
        self._request_max_delay = request_max_delay
        self._request_max_attempts = request_max_attempts

        # prepare the contextVars that will pass the retry policy
        # settings to request method. It's the updater that calls
        # request, not us, so we use contectVars.
        self._token_on_deadline = self._request_on_deadline.set(
            self.continue_update and self.update_on_deadline
        )
        self._token_deadline = self._request_deadline.set(
            self.dead_line if (self.continue_update and self.update_on_deadline) else 0
        )
        self._token_max_delay = self._request_max_delay.set(self.max_delay)
        self._token_max_attempts = self._request_max_attempts.set(self.max_attempts)

        # track this one from here on
        self.track_updater = self.update_result["updaters"][self._updater]
        self.updaters_started += 1
        self.track_updater.update(
            {"log": f"{self._updaters_count_log}", "status": "started"}
        )

    def updater_done(self) -> None:
        """Register active updater as successfully done."""
        self.updaters_successful += 1
        self.track_updater.update(
            {"log": f"{self._updaters_count_log}", "status": "done"}
        )

    def raise_or_continue(self, err: BaseException) -> bool:
        """
        Evaluate error, confirm error should raise or not.

        In default, non continue_update, mode, all errors
        should raise. When in continue_update mode, timeouts
        may be ignored and not raised.

        Record error information in update status.

        :param err: error caught that needs to be evaluated
        :return: True to raise and False to continue
        """
        should_raise: bool = False
        self.done_at = time.monotonic()

        if isinstance(err, EnvoyDeadlineExceeded):
            # signal from request it found time expired
            # at start of a request. This may occur if
            # an updater uses multiple request and one is slow
            # or an updater runs late in series were timeouts
            # happened already.
            self.updaters_timed_out += 1
            error = f"{type(err).__name__} {err!s}"
            status = "deadline"
        elif isinstance(err, TimeoutError):
            # timeout reraised by request after retries
            # are exhausted by attempts or time
            self.updaters_timed_out += 1
            error = f"Timeout {err!s}"
            status = "timeout"
        elif isinstance(err, aiohttp.ClientError):
            # clienterror reraised by request after retries
            # are exhauseted by attempts or time
            error = f"aiohttp ClientError {err!s}"
            status = "error"
            should_raise = True
        else:
            # any other error to register and reraise
            error = f"{type(err).__name__} {err!s}"
            status = "error"
            should_raise = True
        # update the updater results
        self.track_updater.update(
            {
                "status": status,
                "error": error,
                "log": f"failed, {self._result}",
            }
        )
        # update overall results
        self.update_result.update({"error": error})

        # signal raise if not in continue_update mode
        # or if error must raise anyhow
        return bool(not self.continue_update or should_raise)

    def loop_cleanup(self) -> None:
        """Cleanup in finally stage of try inside loop."""
        # reset contextVars set in loop prep
        self._request_on_deadline.reset(self._token_on_deadline)
        self._request_deadline.reset(self._token_deadline)
        self._request_max_delay.reset(self._token_max_delay)
        self._request_max_attempts.reset(self._token_max_attempts)

    def loop_exit(self) -> bool:
        """
        Evaluate time left at the end of an updater loop.
        Update status as this is at updater.update completion.

        :return: True to break from updater loop, False if not
        """
        # coverage is percentage of successful updaters
        self.coverage = int(
            round(100 * (self.updaters_successful) / self.updaters_count, 0)
        )
        self.update_result.update({"coverage": self.coverage})

        self.done_at = time.monotonic()
        result = f"{self.track_updater['status']}, {self._result}"
        self.previous_done_at = self.done_at
        time_left = self.dead_line - self.done_at
        time_info = f", max_delay {self.max_delay}"

        if not self.continue_update:
            # if not in continue_update mode ignore this
            self.track_updater.update({"log": f"{result}{time_info}"})
            return False

        if self.update_on_deadline:
            time_info = f", time left: {round(time_left, 1)} of {self.max_delay}"
        _LOGGER.debug("Update by %s, %s", self._updater, f"{result}{time_info}")
        self.track_updater.update({"log": f"{result}{time_info}"})

        # force break from loop if on deadline,
        # no time left and not all updaters are done.
        if (
            (self.updaters_started < self.updaters_count)
            and self.update_on_deadline
            and (time_left <= 0)
        ):
            self.dead_lined = "Update deadline reached, " + self._updaters_count_log
            self.update_result.update({"error": self.dead_lined})
            # signal to break from loop
            return True

        return False

    def loop_evaluate(self) -> bool:
        """
        Once all updaters are done evaluate if it was successful.

        :return: TRue if success, False if all failed
        """
        self.success = (
            self.updaters_started > 0
            and self.updaters_successful == self.updaters_count
        )
        self.partial = (
            not self.success and self.updaters_successful > 0 and self.continue_update
        )
        self.all_timed_out = (
            self.updaters_count > 0 and self.updaters_timed_out == self.updaters_started
        )

        # backward compatible, no updaters was never raised and updated data
        # warn and add as failed result, but do not raise
        if not self.updaters_count:
            self.update_result.update({"error": "No updaters registered"})
            self.abort()
            _LOGGER.warning("No updaters registered")

        # if all updaters timed out signal to raise EnvoyCommunicationError
        if self.all_timed_out:
            _msg = (
                # use dead_lined message if it happened and loop was exited early
                self.dead_lined
                if bool(self.dead_lined)
                else (
                    f"Timeout for all tried updaters ({self.updaters_timed_out} of {self.updaters_count})"
                )
            )
            self.update_result.update({"error": _msg})
            return False
        return True

    def end(self) -> bool:
        """
        End of update run, check for partial data to signal. This is
        after _validate_update.

        :return: true if all ok, false if not success and partial data
        """
        self.update_result.update({"success": self.success, "partial": self.partial})
        return not (not self.success and self.partial)

    @property
    def _updaters_count_log(self) -> str:
        """Return current counts of updaters as string."""
        return (
            f"updater count: {self.updaters_count}, "
            + f"started: {self.updaters_started} of which "
            + f"success: {self.updaters_successful}, "
            + f"time-outs: {self.updaters_timed_out}"
        )

    @property
    def _result(self) -> str:
        """Return result string build from current time information, coverage and count of updaters."""
        return (
            "took: "
            + f"{round(self.done_at - self.previous_done_at, 1)}/"
            + f"{round(self.done_at - self.update_start, 1)}, "
            + f"result: {self.coverage}, "
            + self._updaters_count_log
        )

    @property
    def err_msg(self) -> str:
        """Return content of error entry in update results"""
        return self.update_result.get("error", "")

    def set_err(
        self, message: str | None = None, err: BaseException | None = None
    ) -> None:
        """
        Add or update existing error message in update result. Combines
        passed message, error name and description into error entry. If neither parameter is passed, error status will be blank.

        :param message: optional message string to add, defaults to None
        :param err: optional error to add, defaults to None
        """
        self.update_result.update(
            {
                "error": (
                    f"{message or ''}"
                    + ("" if err is None else f" {type(err).__name__} {err!s}")
                )
                .replace("  ", " ")
                .strip(),
            }
        )

    def abort(self) -> None:
        """Call before final raise to add results to failed history."""
        self._failure_history.append(self.update_result)
