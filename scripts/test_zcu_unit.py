#!/usr/bin/env python3
"""Toy-graph unit tests for hold-and-wait ZCU (not a paper result)."""
from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

import simpy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from amhs.paths import FOOTPRINT_MM  # noqa: E402
from amhs.zcusim import DeadlockError, ZCUNetwork  # noqa: E402


@dataclass
class ToyVeh:
    name: str
    port: str = ""
    free_at: float = 0.0


def cap1_length():
    # floor(L / FOOTPRINT) == 1 and L is enough that time > 0.
    return FOOTPRINT_MM + 1.0


def triangle_plus_spurs():
    """Unidirectional 3-cycle n1->n2->n3->n1, plus in: n0->n1 and out: n2->n4."""
    L = cap1_length()
    speed = 1500.0
    t = L / speed

    def rail(frm, to):
        return {"bay": "X", "frm": frm, "to": to, "length": L, "curve": 0, "speed": speed, "time": t}

    rails = {
        "r_in": rail("n0", "n1"),
        "r12": rail("n1", "n2"),
        "r23": rail("n2", "n3"),
        "r31": rail("n3", "n1"),
        "r_out": rail("n2", "n4"),
    }
    return rails, t


def test_two_vehicles_rotate():
    rails, t = triangle_plus_spurs()
    env = simpy.Environment()
    net = ZCUNetwork(env, rails)
    a, b = ToyVeh("A"), ToyVeh("B")
    log = []

    def boot():
        yield from net.occupy("A", "r12")
        yield from net.occupy("B", "r23")

    def lap(veh, path, n_laps):
        for _ in range(n_laps):
            for rn in path:
                held = net.holding_rail(veh.name)
                w = yield from net._acquire(veh, rn)
                assert net.holding_rail(veh.name) == rn
                if held is not None and held != rn:
                    assert held not in (net.occupants.get(held, []) if False else [])
                    assert veh.name not in net.occupants[held]
                    assert veh.name in net.occupants[rn]
                log.append((env.now, veh.name, held, rn, w, net.holding_rail(veh.name)))
                yield env.timeout(t)
        err = net.invariants_ok()
        assert err is None, err

    env.process(boot())
    env.process(lap(a, ["r23", "r31", "r12"], 3))
    env.process(lap(b, ["r31", "r12", "r23"], 3))
    env.run()
    err = net.invariants_ok()
    assert err is None, err
    assert net.n_early_release_violations == 0
    assert net.deadlock is None
    # Two vehicles on a capacity-3 cycle should rotate without filling it.
    # They may still wait briefly for the other's current rail.
    assert net.n_double_hold_violations == 0
    print(
        f"OK rotate: waits={net.n_waits} block_s={net.block_s:.4f} "
        f"hold_while_wait={net.n_hold_while_wait} guard={net.n_cycle_guard}"
    )


def test_full_cycle_deadlock_detected():
    rails, t = triangle_plus_spurs()
    env = simpy.Environment()
    net = ZCUNetwork(env, rails)
    vehs = [ToyVeh("A"), ToyVeh("B"), ToyVeh("C")]

    def boot():
        yield from net.occupy("A", "r12")
        yield from net.occupy("B", "r23")
        yield from net.occupy("C", "r31")

    def move(veh, nxt):
        yield from net._acquire(veh, nxt)
        yield env.timeout(t)

    env.process(boot())
    env.process(move(vehs[0], "r23"))
    env.process(move(vehs[1], "r31"))
    env.process(move(vehs[2], "r12"))
    try:
        env.run()
    except DeadlockError as e:
        print(f"OK deadlock detected: {e}")
        assert net.deadlock is not None
        return
    raise AssertionError("expected DeadlockError when a 3-cycle of cap-1 is full")


def test_guard_blocks_entry_rotators_proceed():
    rails, t = triangle_plus_spurs()
    env = simpy.Environment()
    net = ZCUNetwork(env, rails)
    a, b, c = ToyVeh("A"), ToyVeh("B"), ToyVeh("C")
    entered = []

    def boot():
        yield from net.occupy("A", "r12")
        yield from net.occupy("B", "r23")
        yield from net.occupy("C", "r_in")

    def rotate(veh, path, n_laps):
        for _ in range(n_laps):
            for rn in path:
                yield from net._acquire(veh, rn)
                yield env.timeout(t)

    def try_enter():
        # C holds r_in and wants r12. Cycle cap=3, two already inside; entry
        # would fill the cycle. The guard must hold C on r_in.
        yield from net._acquire(c, "r12")
        entered.append(env.now)
        yield env.timeout(t)

    env.process(boot())
    env.process(rotate(a, ["r23", "r31", "r12"], 2))
    env.process(rotate(b, ["r31", "r12", "r23"], 2))
    env.process(try_enter())
    env.run(until=t * 20)
    err = net.invariants_ok()
    assert err is None, err
    assert net.n_cycle_guard >= 1, "cycle guard should have fired"
    assert not entered, f"outsider entered the full-cycle-threat at t={entered}"
    assert net.holding_rail("C") == "r_in", net.holding_rail("C")
    assert net.n_early_release_violations == 0
    # A and B should have finished their laps (not stuck behind C).
    assert net.holding_rail("A") is not None
    assert net.holding_rail("B") is not None
    assert "C" not in net.occupants["r12"]
    print(
        f"OK guard: guard_fires={net.n_cycle_guard} C_holds={net.holding_rail('C')} "
        f"A={net.holding_rail('A')} B={net.holding_rail('B')} waits={net.n_waits}"
    )


def test_guard_releases_when_insider_exits():
    rails, t = triangle_plus_spurs()
    env = simpy.Environment()
    net = ZCUNetwork(env, rails)
    a, b, c = ToyVeh("A"), ToyVeh("B"), ToyVeh("C")
    entered = []

    def boot():
        yield from net.occupy("A", "r12")
        yield from net.occupy("B", "r23")
        yield from net.occupy("C", "r_in")

    def a_then_exit():
        yield from net._acquire(a, "r23")
        yield env.timeout(t)
        yield from net._acquire(a, "r_out")
        yield env.timeout(t)

    def b_shift():
        # Free r23 so A can advance, then remain on r31 (still on the cycle).
        yield from net._acquire(b, "r31")
        yield env.timeout(t)

    def try_enter():
        yield from net._acquire(c, "r12")
        entered.append(env.now)
        yield env.timeout(t)

    env.process(boot())
    env.process(a_then_exit())
    env.process(b_shift())
    env.process(try_enter())
    env.run()
    err = net.invariants_ok()
    assert err is None, err
    assert entered, "C should enter after A leaves the cycle"
    assert net.holding_rail("C") == "r12"
    assert net.holding_rail("A") == "r_out"
    assert net.n_cycle_guard >= 1
    print(f"OK exit-then-enter: C_enter_t={entered[0]:.4f} guard={net.n_cycle_guard}")


def main():
    test_two_vehicles_rotate()
    test_full_cycle_deadlock_detected()
    test_guard_blocks_entry_rotators_proceed()
    test_guard_releases_when_insider_exits()
    print("All ZCU unit tests passed.")


if __name__ == "__main__":
    main()
