"""Shortest paths and connected components: results, errors and determinism."""

import math

import pytest

from ometeotl_adapters.networks_networkx import NetworkXGraph, NetworkXGraphBackend

BACKEND = NetworkXGraphBackend()


def _graph(edges, directed=False):
    return BACKEND.make_from_edges(edges, directed=directed)


class TestShortestPath:
    """shortest_path and shortest_path_length."""

    def test_weighted_path_prefers_the_cheaper_route(self):
        """The two-hop route at cost 3 beats the direct edge at cost 5."""
        g = _graph([("a", "b", 1), ("b", "c", 2), ("a", "c", 5)])
        assert g.shortest_path("a", "c") == ["a", "b", "c"]
        assert g.shortest_path_length("a", "c") == 3.0

    def test_unweighted_path_counts_hops(self):
        """weighted=False takes the direct edge; the length is the hop count."""
        g = _graph([("a", "b", 1), ("b", "c", 2), ("a", "c", 5)])
        assert g.shortest_path("a", "c", weighted=False) == ["a", "c"]
        length = g.shortest_path_length("a", "c", weighted=False)
        assert length == 1.0 and type(length) is float

    def test_same_node_is_a_zero_length_path(self):
        """A node reaches itself in zero hops, even with a negative edge around."""
        g = _graph([("a", "b", -1.0)], directed=True)
        assert g.shortest_path("a", "a") == ["a"]
        assert g.shortest_path_length("a", "a") == 0.0

    def test_no_path_is_none(self):
        """Disconnected nodes and the wrong way along a directed edge give None."""
        g = _graph([("a", "b", 1.0)], directed=True)
        g.add_node("z")
        for source, target in [("b", "a"), ("a", "z")]:
            assert g.shortest_path(source, target) is None
            assert g.shortest_path_length(source, target) is None
            assert g.shortest_path(source, target, weighted=False) is None
            assert g.shortest_path_length(source, target, weighted=False) is None

    def test_directed_path_follows_the_direction(self):
        """The reverse route is not available in a directed graph."""
        g = _graph([("a", "b", 1), ("b", "c", 1), ("a", "c", 9)], directed=True)
        assert g.shortest_path("a", "c") == ["a", "b", "c"]
        assert g.shortest_path("c", "a") is None

    @pytest.mark.parametrize(
        ("source", "target"),
        [("q", "a"), ("a", "q"), ("q", "q"), (1, "a"), (None, "a")],
    )
    def test_unknown_nodes_are_a_value_error(self, source, target):
        """An unknown (or non-str) endpoint raises ValueError, not NodeNotFound."""
        g = _graph([("a", "b", 1.0)])
        with pytest.raises(ValueError):
            g.shortest_path(source, target)
        with pytest.raises(ValueError):
            g.shortest_path_length(source, target, weighted=False)

    def test_zero_weights_are_allowed(self):
        """A zero-weight edge costs nothing."""
        g = _graph([("a", "b", 0), ("b", "c", 0)])
        assert g.shortest_path_length("a", "c") == 0.0

    def test_negative_weights_work_in_a_directed_graph(self):
        """Bellman-Ford finds the cheaper route through a negative edge."""
        g = _graph(
            [("a", "b", 4), ("a", "c", 2), ("c", "b", -3), ("b", "d", 1)],
            directed=True,
        )
        assert g.shortest_path("a", "d") == ["a", "c", "b", "d"]
        assert g.shortest_path_length("a", "d") == 0.0
        # hop counts ignore the weights
        assert g.shortest_path("a", "b", weighted=False) == ["a", "b"]

    def test_a_negative_cycle_is_a_value_error(self):
        """A reachable negative cycle in a directed graph cannot be solved."""
        g = _graph([("a", "b", 1), ("b", "c", -2), ("c", "b", -2)], directed=True)
        with pytest.raises(ValueError):
            g.shortest_path("a", "c")
        with pytest.raises(ValueError):
            g.shortest_path_length("a", "c")

    def test_a_negative_edge_in_an_undirected_graph_is_a_negative_cycle(self):
        """Walking back and forth over it lowers the cost forever."""
        g = _graph([("a", "b", 1.0), ("b", "c", -1.0)])
        with pytest.raises(ValueError):
            g.shortest_path("a", "c")
        # without weights the negative edge is irrelevant
        assert g.shortest_path("a", "c", weighted=False) == ["a", "b", "c"]

    @pytest.mark.parametrize("target", ["a", "b", "z"], ids=["self", "near", "cut"])
    def test_a_reachable_negative_cycle_fails_whatever_the_target(self, target):
        """Even source == target or an unreachable target: answers agree."""
        g = _graph([("a", "b", -1.0)])
        g.add_node("z")
        with pytest.raises(ValueError, match="shortest path"):
            g.shortest_path("a", target)
        with pytest.raises(ValueError, match="shortest path"):
            g.shortest_path_length("a", target)

    def test_a_negative_cycle_elsewhere_does_not_matter(self):
        """Only cycles reachable from the source make the question unsolvable."""
        g = _graph([("a", "b", -1.0), ("c", "d", 2.0)])
        assert g.shortest_path("c", "d") == ["c", "d"]
        assert g.shortest_path("c", "c") == ["c"]
        assert g.shortest_path("c", "a") is None

    def test_negative_weights_without_a_cycle_reach_the_target_itself(self):
        """Directed, no cycle: source == target is a zero-length path."""
        g = _graph([("a", "b", -1.0)], directed=True)
        assert g.shortest_path_length("a", "a") == 0.0
        assert g.shortest_path_length("a", "b") == -1.0

    def test_a_length_overflowing_a_float_is_a_value_error(self):
        """Two finite weights can sum to infinity; infinity is never returned."""
        big = 1.5e308
        g = _graph([("a", "b", big), ("b", "c", big)])
        with pytest.raises(ValueError):
            g.shortest_path_length("a", "c")
        with pytest.raises(ValueError):
            g.shortest_path("a", "c")
        assert g.shortest_path_length("a", "c", weighted=False) == 2.0

    def test_no_networkx_exception_escapes(self):
        """Every failure mode of the algorithms is a ValueError."""
        g = _graph([("a", "b", -1.0)])
        for call in (
            lambda: g.shortest_path("a", "b"),
            lambda: g.shortest_path("a", "zz"),
            lambda: g.shortest_path_length("zz", "a"),
        ):
            with pytest.raises(ValueError):
                call()

    def test_the_graph_is_not_modified_by_a_search(self):
        """Algorithms run on a copy."""
        g = _graph([("a", "b", 1.0), ("b", "c", 2.0)])
        before = g.to_dict()
        g.shortest_path("a", "c")
        g.connected_components()
        assert g.to_dict() == before


class TestDeterminism:
    """Equal graphs answer alike even when ties exist and histories differ."""

    DIAMOND = [("s", "m1", 1), ("s", "m2", 1), ("m1", "t", 1), ("m2", "t", 1)]

    @pytest.mark.parametrize("directed", [False, True], ids=["u", "d"])
    @pytest.mark.parametrize("weighted", [True, False], ids=["w", "hops"])
    def test_tied_paths_do_not_depend_on_insertion_order(self, directed, weighted):
        """Every permutation of the edge list yields the same chosen path."""
        import itertools

        answers = set()
        for order in itertools.permutations(self.DIAMOND):
            g = _graph(list(order), directed=directed)
            answers.add(tuple(g.shortest_path("s", "t", weighted=weighted)))
        assert len(answers) == 1

    def test_history_of_removals_does_not_matter(self):
        """Leftover insertion order from removed nodes does not change the path."""
        clean = _graph(self.DIAMOND)
        noisy = NetworkXGraph.create()
        for node in ("t", "m2", "m1", "s", "x"):
            noisy.add_node(node)
        for source, target, weight in reversed(self.DIAMOND):
            noisy.add_edge(target, source, weight)
        noisy.add_edge("x", "t", 1.0)
        noisy.remove_node("x")
        assert noisy == clean
        assert noisy.shortest_path("s", "t") == clean.shortest_path("s", "t")

    def test_the_tie_is_broken_on_sorted_order(self):
        """Pins the choice: the lexicographically first middle node."""
        assert _graph(self.DIAMOND).shortest_path("s", "t") == ["s", "m1", "t"]

    def test_negative_weight_ties_are_deterministic_too(self):
        """The Bellman-Ford route is also history independent."""
        edges = [("s", "a", 2), ("s", "b", 3), ("a", "t", -1), ("b", "t", -2)]
        paths = {
            tuple(_graph(order, directed=True).shortest_path("s", "t"))
            for order in (edges, edges[::-1], edges[1:] + edges[:1])
        }
        assert len(paths) == 1


class TestConnectedComponents:
    """connected_components, weakly connected when directed."""

    def test_undirected_components_are_sorted(self):
        """Each component is sorted and the list is sorted."""
        g = _graph([("d", "c", 1.0), ("a", "b", 1.0), ("b", "a", 1.0)])
        g.add_node("z")
        g.add_node("m")
        assert g.connected_components() == [["a", "b"], ["c", "d"], ["m"], ["z"]]

    def test_directed_components_are_weak(self):
        """Direction is ignored: an in-only node joins its neighbours' component."""
        g = _graph([("a", "z", 1.0), ("b", "z", 1.0), ("x", "y", 1.0)], directed=True)
        assert g.connected_components() == [["a", "b", "z"], ["x", "y"]]

    def test_empty_graph_has_no_component(self):
        """No node, no component."""
        assert NetworkXGraph.create().connected_components() == []
        assert NetworkXGraph.create(directed=True).connected_components() == []

    def test_a_self_loop_is_a_component_of_one(self):
        """A loop connects nothing else."""
        g = _graph([("a", "a", 1.0)])
        assert g.connected_components() == [["a"]]


def test_results_are_finite_floats():
    """Lengths are plain finite floats."""
    g = _graph([("a", "b", 2)])
    length = g.shortest_path_length("a", "b")
    assert type(length) is float and math.isfinite(length)


class TestSearchCache:
    """The sorted copy is built once per state and dropped by every mutation."""

    def test_repeated_queries_reuse_the_copy(self):
        """An unchanged graph is not re-sorted for every query."""
        g = _graph([("a", "b", 1.0), ("b", "c", 1.0)])
        g.shortest_path("a", "c")
        cached = g._search_graph  # pylint: disable=protected-access
        g.shortest_path("c", "a")
        g.shortest_path_length("a", "b", weighted=False)
        assert g._search_graph is cached  # pylint: disable=protected-access

    @pytest.mark.parametrize(
        "mutate",
        [
            lambda g: g.add_edge("a", "c", 0.5),
            lambda g: g.add_edge("a", "b", 5.0),
            lambda g: g.remove_edge("a", "b"),
            lambda g: g.remove_node("b"),
            lambda g: g.add_node("d"),
        ],
        ids=["add", "reweigh", "rm-edge", "rm-node", "node"],
    )
    def test_every_mutation_is_seen_by_the_next_query(self, mutate):
        """The answer after a mutation equals a fresh graph's answer."""
        g = _graph([("a", "b", 1.0), ("b", "c", 1.0)])
        g.shortest_path("a", "c")
        mutate(g)
        fresh = NetworkXGraph.from_dict(g.to_dict())
        for source, target in [("a", "c"), ("c", "a"), ("a", "a")]:
            if g.has_node(source) and g.has_node(target):
                assert g.shortest_path(source, target) == fresh.shortest_path(
                    source, target
                )

    def test_a_negative_weight_added_later_switches_to_bellman_ford(self):
        """The negative-weight flag is recomputed with the copy."""
        g = _graph([("a", "b", 1.0)], directed=True)
        assert g.shortest_path_length("a", "b") == 1.0
        g.add_edge("a", "c", -3.0)
        g.add_edge("c", "b", 1.0)
        assert g.shortest_path("a", "b") == ["a", "c", "b"]
        assert g.shortest_path_length("a", "b") == -2.0

    def test_a_refused_mutation_keeps_answers_right(self):
        """A refused add_edge changes nothing, cache included."""
        g = _graph([("a", "b", 1.0)])
        before = g.shortest_path("a", "b")
        with pytest.raises(ValueError):
            g.add_edge("a", "b", float("nan"))
        assert g.shortest_path("a", "b") == before
        assert g.get_edge_weight("a", "b") == 1.0
