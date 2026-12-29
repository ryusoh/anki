"""Rebuild the two reviewer documents at the next card boundary."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any


@dataclass
class _Resume:
    original_card: Any
    answer_shown: bool
    text: str | None = None
    redrawn_card: Any = None


class ReviewRefresh:
    def __init__(self, answer_hook: Any) -> None:
        self._answer_hook = answer_hook
        self._reviewer: Any = None
        self._answered = False
        self._resume: _Resume | None = None

    def prepare(self, mw: Any) -> None:
        self._resume = None
        if mw.state != "review" or not mw.web.isVisible():
            return
        reviewer = mw.reviewer
        if reviewer.card is None or reviewer.state not in ("question", "answer"):
            return
        # Anki reloads each graded card from the database while this hook has listeners.
        if self._reviewer is None:
            self._answer_hook.append(self._after_grade)
        self._reviewer = reviewer
        self._answered = False
        if reviewer.state == "answer":
            self._resume = _Resume(reviewer.card, True, reviewer.typedAnswer)
        elif reviewer.typeCorrect:
            pending = self._resume = _Resume(reviewer.card, False)

            def got_text(value: Any) -> None:
                if self._resume is pending and isinstance(value, str) and value:
                    pending.text = value
                    if pending.redrawn_card is not None:
                        self._restore(pending)

            reviewer.web.evalWithCallback("getTypedAnswer();", got_text)

    def _after_grade(self, reviewer: Any, card: Any, ease: int) -> None:
        if reviewer is self._reviewer and card is reviewer.card:
            self._resume = None
            self._answered = True
            # Anki 25.02 calls _initWeb() in nextCard() when _reps is None,
            # after fetching a valid card and before showing its question.
            if hasattr(reviewer, "_reps") and callable(getattr(reviewer, "_initWeb", None)):
                reviewer._reps = None

    def question_shown(self, card: Any) -> None:
        if self._answered:
            self.cancel()
        pending = self._resume
        if pending is None:
            return
        reviewer = self._reviewer
        if (
            pending.redrawn_card is not None
            or reviewer.previous_card is not pending.original_card
            or card.id != pending.original_card.id
        ):
            self._resume = None
            return
        pending.redrawn_card = card
        if pending.answer_shown:
            # Let Anki finish installing its question timers before changing sides.
            reviewer.mw.progress.single_shot(0, lambda: self._restore(pending))
        elif pending.text:
            self._restore(pending)

    def _restore(self, pending: _Resume) -> None:
        if self._resume is not pending:
            return
        self._resume = None
        reviewer = self._reviewer
        if (
            reviewer.card is not pending.redrawn_card
            or reviewer.state != "question"
            or reviewer.mw.state != "review"
            or not reviewer.web.isVisible()
        ):
            return
        if pending.answer_shown:
            reviewer.typedAnswer = pending.text
            reviewer._showAnswer()
        elif reviewer.typeCorrect:
            # The reviewer queues question rendering behind media and MathJax.
            reviewer.web.eval(
                "if (typeof _queueAction === 'function') _queueAction(() => {"
                "const field = document.getElementById('typeans');"
                f"if (field && !field.value) field.value = {json.dumps(pending.text)};"
                "});"
            )

    def cancel(self) -> None:
        self._resume = None
        if self._reviewer is not None:
            self._answer_hook.remove(self._after_grade)
            self._reviewer = None
        self._answered = False
