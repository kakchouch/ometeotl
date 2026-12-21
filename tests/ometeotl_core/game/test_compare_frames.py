"""Tests for ometeotl_core.game.utility.compare_frames (F-41)."""

import functools
import itertools
import math

import pytest

import ometeotl_core.game as game_package
from ometeotl_core.game.utility import (
    _finite_comparison_vector,
    compare_frames,
    preference_sort_key,
)
from ometeotl_core.model.utility import UtilityFrame


def _scalar(value: float, **metadata) -> UtilityFrame:
    return UtilityFrame(value=value, framework_id="fw", metadata=dict(metadata))


def _vector(*values: float, **metadata) -> UtilityFrame:
    return UtilityFrame(value=list(values), framework_id="fw", metadata=dict(metadata))


def _corrupted_vector(*values, **metadata) -> UtilityFrame:
    """A valid vector frame, then *values* written over it.

    Construction refuses this value: only a later write can produce it. The
    game layer must still refuse it, and does so on purpose, not as a
    duplicate: ``value`` can be reassigned or its list edited in place, and
    ``metadata["comparison_values"]``, which wins over ``value`` for the
    comparison, is free-form metadata no construction checks.
    """
    frame = _vector(*([0.0] * len(values)), **metadata)
    frame.value = list(values)
    return frame


def _with_comparison(*values: float, shown: float = 0.0) -> UtilityFrame:
    """A frame whose displayed value differs from its comparison vector."""
    return _scalar(shown, comparison_values=list(values))


def test_is_exported_from_the_game_package():
    """Is exported from the game package."""
    assert game_package.compare_frames is compare_frames
    assert "compare_frames" in game_package.__all__


class TestScalar:
    """Scalar behaviour."""

    def test_higher_is_preferred(self):
        """Higher is preferred."""
        assert compare_frames(_scalar(3.0), _scalar(2.0)) == 1
        assert compare_frames(_scalar(2.0), _scalar(3.0)) == -1

    def test_equal_values_are_equivalent(self):
        """Equal values are equivalent."""
        assert compare_frames(_scalar(2.0), _scalar(2.0)) == 0

    def test_negative_values_follow_the_same_order(self):
        """Negative values follow the same order."""
        assert compare_frames(_scalar(-1.0), _scalar(-5.0)) == 1

    def test_returns_exactly_minus_one_zero_or_one(self):
        """The magnitude of the gap never leaks into the answer."""
        assert compare_frames(_scalar(1e9), _scalar(-1e9)) == 1
        assert compare_frames(_scalar(0.0001), _scalar(0.0002)) == -1


class TestLexicographic:
    """Lexicographic behaviour."""

    def test_first_differing_criterion_decides(self):
        """First differing criterion decides."""
        # The second criterion is far better for b, but the first decides.
        assert compare_frames(_vector(2.0, 0.0), _vector(1.0, 1000.0)) == 1
        assert compare_frames(_vector(1.0, 1000.0), _vector(2.0, 0.0)) == -1

    def test_ties_fall_through_to_the_next_criterion(self):
        """Ties fall through to the next criterion."""
        assert compare_frames(_vector(1.0, 5.0, 2.0), _vector(1.0, 5.0, 3.0)) == -1
        assert compare_frames(_vector(1.0, 6.0, 0.0), _vector(1.0, 5.0, 9.0)) == 1

    def test_identical_vectors_are_equivalent(self):
        """Identical vectors are equivalent."""
        assert compare_frames(_vector(1.0, 2.0), _vector(1.0, 2.0)) == 0

    def test_unrelated_metadata_and_one_sided_labels_do_not_matter(self):
        """Only comparison values decide; a frame without labels matches any."""
        a = UtilityFrame(
            value=[1.0, 2.0],
            framework_id="fw",
            criteria_labels=["x", "y"],
            metadata={"note": "a"},
        )
        b = UtilityFrame(value=[1.0, 2.0], framework_id="fw")
        assert compare_frames(a, b) == 0


class TestComparability:
    """Frames of different frameworks or criteria are refused (F-41, G-6)."""

    def test_different_frameworks_are_refused(self):
        """Two interpretive frameworks do not share a preference order."""
        a = UtilityFrame(value=1.0, framework_id="fw-a")
        b = UtilityFrame(value=1.0, framework_id="fw-b")
        with pytest.raises(ValueError, match="different frameworks"):
            compare_frames(a, b)

    def test_differently_labelled_criteria_are_refused(self):
        """Profit against risk must not rank silently."""
        a = UtilityFrame(
            value=[5.0, 1.0], framework_id="fw", criteria_labels=["profit", "risk"]
        )
        b = UtilityFrame(
            value=[1.0, 5.0], framework_id="fw", criteria_labels=["risk", "profit"]
        )
        with pytest.raises(ValueError, match="different criteria"):
            compare_frames(a, b)

    @pytest.mark.parametrize(
        "bad",
        [(1.0, 2.0), [None], ["3"], [True], 10**400, [10**400], "1.5", [[1.0]]],
        ids=["tuple", "none", "str", "bool", "huge", "huge-item", "str-scalar", "nest"],
    )
    def test_non_numeric_comparison_values_are_a_value_error(self, bad):
        """No TypeError or OverflowError escapes, and nothing is coerced."""
        frame = UtilityFrame(
            value=0.0, framework_id="fw", metadata={"comparison_values": bad}
        )
        with pytest.raises(ValueError, match="Cannot compare utility frames"):
            compare_frames(frame, _scalar(1.0))
        with pytest.raises(ValueError, match="Cannot compare utility frames"):
            compare_frames(_scalar(1.0), frame)


class TestComparisonValuesMetadata:
    """Comparison values metadata behaviour."""

    def test_comparison_values_take_precedence_over_value(self):
        """A frame is compared on what _finite_comparison_vector exposes."""
        a = _with_comparison(1.0, shown=100.0)
        b = _with_comparison(2.0, shown=-100.0)
        assert compare_frames(a, b) == -1

    def test_scalar_comparison_values_are_accepted(self):
        """Scalar comparison values are accepted."""
        a = _scalar(0.0, comparison_values=5.0)
        b = _scalar(9.0, comparison_values=4.0)
        assert compare_frames(a, b) == 1

    def test_scalar_and_vector_frames_compare_on_their_vectors(self):
        """Scalar and vector frames compare on their vectors."""
        assert compare_frames(_scalar(1.0), _with_comparison(1.0, shown=-7.0)) == 0


class TestOrderProperties:
    """Order properties behaviour."""

    VECTORS = [
        (0.0,),
        (1.0,),
        (-1.0,),
        (1.0, 2.0),
        (1.0, 3.0),
        (2.0, -5.0),
        (2.0, -5.0),
        (0.0, 0.0),
    ]

    @staticmethod
    def _frames_of_length(length: int) -> list[UtilityFrame]:
        return [
            _vector(*vector)
            for vector in TestOrderProperties.VECTORS
            if len(vector) == length
        ]

    @pytest.mark.parametrize("length", [1, 2])
    def test_antisymmetry(self, length):
        """Antisymmetry."""
        frames = self._frames_of_length(length)
        for left, right in itertools.product(frames, repeat=2):
            assert compare_frames(left, right) == -compare_frames(right, left)

    @pytest.mark.parametrize("length", [1, 2])
    def test_reflexive_and_transitive(self, length):
        """Reflexive and transitive."""
        frames = self._frames_of_length(length)
        for a in frames:
            assert compare_frames(a, a) == 0
        for a, b, c in itertools.product(frames, repeat=3):
            if compare_frames(a, b) >= 0 and compare_frames(b, c) >= 0:
                assert compare_frames(a, c) >= 0

    def test_agrees_with_preference_sort_key(self):
        """The vector part of the sort key orders pairs exactly as compare_frames."""
        frames = [
            _vector(*vector)
            for vector in [
                (1.0, 2.0),
                (1.0, 3.0),
                (2.0, -5.0),
                (2.0, -5.0),
                (-2.0, 9.0),
                (0.0, 0.0),
                (-0.0, 0.0),
            ]
        ]
        frames += [_scalar(1.0), _with_comparison(1.0, 2.0, shown=9.0)]
        frames += [_scalar(0.5), _scalar(1.5)]
        for a, b in itertools.product(frames, repeat=2):
            vector_a = _finite_comparison_vector(a, "a")
            vector_b = _finite_comparison_vector(b, "b")
            if len(vector_a) != len(vector_b):
                continue
            key_a = preference_sort_key(vector_a, "same-id")[0]
            key_b = preference_sort_key(vector_b, "same-id")[0]
            expected = 1 if key_a < key_b else -1 if key_b < key_a else 0
            assert compare_frames(a, b) == expected

    def test_sorting_with_compare_frames_matches_the_ranking_order(self):
        """Sorting with compare frames matches the ranking order."""
        frames = [
            _vector(1.0, 9.0),
            _vector(2.0, 0.0),
            _vector(1.0, 10.0),
            _vector(-3.0, 4.0),
        ]
        by_compare = sorted(
            frames,
            key=functools.cmp_to_key(lambda x, y: compare_frames(y, x)),
        )
        by_key = sorted(
            frames,
            key=lambda f: preference_sort_key(_finite_comparison_vector(f, "f"), "id"),
        )
        assert by_compare == by_key


class TestRefusals:
    """Refusals behaviour."""

    def test_length_mismatch_raises(self):
        """Length mismatch raises."""
        with pytest.raises(ValueError, match="same length"):
            compare_frames(_vector(1.0), _vector(1.0, 0.0))

    def test_a_prefix_is_not_silently_below_its_extension(self):
        """Python would say (1,) < (1, 0); the game layer refuses to say so."""
        with pytest.raises(ValueError):
            compare_frames(_vector(1.0, 0.0), _vector(1.0))

    def test_scalar_against_vector_of_two_raises(self):
        """Scalar against vector of two raises."""
        with pytest.raises(ValueError):
            compare_frames(_scalar(1.0), _vector(1.0, 2.0))

    @pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
    def test_non_finite_value_raises_on_either_side(self, bad):
        """Non finite value raises on either side."""
        good = _vector(1.0, 2.0)
        broken = _corrupted_vector(1.0, bad)
        with pytest.raises(ValueError, match="finite"):
            compare_frames(broken, good)
        with pytest.raises(ValueError, match="finite"):
            compare_frames(good, broken)

    def test_non_finite_scalar_raises(self):
        """Non finite scalar raises."""
        with pytest.raises(ValueError, match="finite"):
            compare_frames(_scalar(math.nan), _scalar(math.nan))

    def test_non_finite_comparison_values_raise(self):
        """Non finite comparison values raise."""
        with pytest.raises(ValueError, match="finite"):
            compare_frames(_with_comparison(math.inf), _scalar(1.0))


@pytest.mark.parametrize(
    "value, error",
    [
        (math.nan, ValueError),
        (math.inf, ValueError),
        ("1.5", TypeError),
        (True, TypeError),
        (None, TypeError),
        ([1.0, "2"], TypeError),
        ([1.0, math.nan], ValueError),
    ],
)
def test_a_frame_refuses_at_construction_what_from_dict_refuses(value, error):
    """A frame holds finite real numbers: "1.5" and True are not converted."""
    with pytest.raises(error):
        UtilityFrame(value=value, framework_id="fw")


def test_the_ranking_aggregation_reads_comparison_values_strictly():
    """Rankings used to convert "1.5" with float(); compare_frames refused it.
    Both now read the same values the same way."""
    from ometeotl_core.game.utility import _aggregate_comparison_vectors

    good = _with_comparison(1.0)
    text = _scalar(0.0, comparison_values=["1.5"])

    assert _aggregate_comparison_vectors([good, good], [0.5, 0.5]) == [1.0]
    with pytest.raises(ValueError, match="real number"):
        _aggregate_comparison_vectors([good, text], [0.5, 0.5])
    with pytest.raises(ValueError, match="real number"):
        compare_frames(good, text)


@pytest.mark.parametrize("weight", ["0.5", True, math.nan, None])
def test_weighted_sum_utility_refuses_a_weight_that_is_not_a_finite_number(weight):
    """A metric weight is read strictly, as every other number."""
    from ometeotl_core.game.utility import WeightedSumUtility

    with pytest.raises((TypeError, ValueError)):
        WeightedSumUtility("fw", {"m": weight})
