"""Hold-and-wait zone-control (ZCU) travel model.

Zone definition
---------------
Each directed rail is one zone. Capacity is the same rail-capacity formula as
``amhs.railsim``: max(1, floor(length / (SIZE + MIN_DISTANCE))). The SMAT2022
workbook has a ZCU table (names only) and Address columns ZCU_NAME / ZCU_TYPE
(STOP, RESET, NONE). Those describe junction stop/reset controllers; the
workbook does not list which rails belong to which zone. This module does not
invent a multi-rail zone map. Multi-rail zones and SMAT-style junction mutex
(STOP until RESET) remain limitations.

Hold-and-wait
-------------
A vehicle keeps its current zone until a slot on the next zone is granted,
then occupies the next zone and only then releases the current one. The
handoff is atomic in SimPy (no yield between occupy-next and release-current),
so a vehicle is never recorded on two zones, and it never releases early in
order to wait.

Deadlock prevention
-------------------
On a unidirectional cyclic graph, hold-and-wait can deadlock if a directed
cycle of zones is filled: each occupant waits for the next zone, which is
already at capacity. The admission rule is:

    After the atomic handoff, no directed cycle of zones may be at capacity.

Equivalently, a vehicle may enter a zone that would become full only if that
zone does not close a cycle of otherwise-full zones. A vehicle already on such
a cycle may still rotate: releasing its current zone leaves a hole, so the
cycle is not full after the handoff. Admission is FIFO for waiters who pass
this test; a waiter blocked only by the cycle invariant does not block a later
waiter who can legally take the slot (for example a vehicle rotating inside
the cycle).

The rule is checked on the live subgraph of zones that would be full after the
handoff (a reachability search), not on a precomputed list of simple cycles.
That avoids missing long cycles and avoids a heavy cycle enumeration at start.

If a run is nevertheless deadlocked — every waiter is blocked, and every
occupant of a needed zone is itself a waiter — ``DeadlockError`` is raised
immediately. A parked idle vehicle (holding a zone but not waiting) is *not*
treated as a deadlock, because it may later be assigned a job and move. The
simulator also bounds ``env.run`` with a finite until-time so a missed
detection cannot hang the process.

Assignment
----------
This module does not estimate blocking for the dispatcher. ``t_eta`` stays
the static shortest-path time unless a caller computes something else from
current holds and queues.
"""
from __future__ import annotations

from collections import defaultdict, deque

import simpy

from amhs.paths import port_segments, rail_capacity, segments_time


class DeadlockError(RuntimeError):
    """Hold-and-wait deadlock: no waiter can be admitted and no holder can move."""


class _Waiter:
    __slots__ = ("veh", "nxt", "cur", "event", "t0", "guarded")

    def __init__(self, veh, nxt, cur, event, t0):
        self.veh = veh
        self.nxt = nxt
        self.cur = cur
        self.event = event
        self.t0 = t0
        self.guarded = False


class ZCUNetwork:
    def __init__(self, env: simpy.Environment, rails: dict):
        self.env = env
        self.rails = rails
        self.capacity = {name: rail_capacity(r["length"]) for name, r in rails.items()}
        self.occ = {name: 0 for name in rails}
        self.occupants: dict[str, list[str]] = {name: [] for name in rails}
        self.out_by_node = defaultdict(list)
        for name, r in rails.items():
            self.out_by_node[r["frm"]].append((name, r["to"]))
        # veh.name -> rail currently held
        self.hold: dict[str, str] = {}
        self.queues: dict[str, deque] = defaultdict(deque)
        self.waiting: dict[str, _Waiter] = {}
        self.n_waits = 0
        self.block_s = 0.0
        self.n_cycle_guard = 0
        self.cycle_guard_wait_s = 0.0
        self.n_hold_while_wait = 0
        self.n_early_release_violations = 0
        self.n_double_hold_violations = 0
        self.deadlock: str | None = None

    def holding_rail(self, veh_name: str):
        return self.hold.get(veh_name)

    def _full_after(self, rail: str, current, nxt) -> bool:
        occ = self.occ[rail]
        if rail == nxt:
            occ += 1
        if current is not None and rail == current and current != nxt:
            occ -= 1
        return occ >= self.capacity[rail]

    def would_fill_cycle(self, current, nxt) -> bool:
        """True if occupy(nxt)+release(current) would fill a directed zone cycle."""
        if self.occ[nxt] + 1 < self.capacity[nxt]:
            return False
        frm = self.rails[nxt]["frm"]
        to = self.rails[nxt]["to"]
        if frm == to:
            return True
        seen = {to}
        stack = [to]
        while stack:
            u = stack.pop()
            if u == frm:
                return True
            for rn, v in self.out_by_node[u]:
                if rn == nxt:
                    continue
                if v in seen:
                    continue
                if self._full_after(rn, current, nxt):
                    seen.add(v)
                    stack.append(v)
        return False

    def can_grant(self, current, nxt) -> bool:
        if self.occ[nxt] >= self.capacity[nxt]:
            return False
        if self.would_fill_cycle(current, nxt):
            return False
        return True

    def _handoff(self, veh_name: str, nxt: str):
        """Occupy nxt, then release the current zone. No yield."""
        cur = self.hold.get(veh_name)
        if cur == nxt:
            return
        if self.occ[nxt] >= self.capacity[nxt]:
            raise RuntimeError(f"handoff overflow on {nxt} for {veh_name}")
        self.occ[nxt] += 1
        self.occupants[nxt].append(veh_name)
        if cur is not None:
            # Release only after the next slot is already taken.
            self.occ[cur] -= 1
            self.occupants[cur].remove(veh_name)
            if self.occ[cur] < 0:
                raise RuntimeError(f"negative occupancy on {cur}")
        self.hold[veh_name] = nxt
        if veh_name in self.waiting:
            del self.waiting[veh_name]

    def _try_admit(self):
        progress = True
        while progress:
            progress = False
            # Snapshot keys: queues only shrink/grow by this method or enqueue.
            for rail in list(self.queues):
                q = self.queues[rail]
                if not q:
                    continue
                granted = None
                for w in q:
                    if self.occ[rail] >= self.capacity[rail]:
                        break
                    if self.would_fill_cycle(w.cur, rail):
                        if not w.guarded:
                            w.guarded = True
                            self.n_cycle_guard += 1
                        continue
                    granted = w
                    break
                if granted is None:
                    continue
                q.remove(granted)
                self._handoff(granted.veh, rail)
                if not granted.event.triggered:
                    granted.event.succeed()
                progress = True

    def _needed_holders(self) -> set[str]:
        holders: set[str] = set()
        for w in self.waiting.values():
            holders.update(self.occupants.get(w.nxt, ()))
            # If the slot is free but the cycle guard blocks, holders of the
            # would-be-full cycle (rails that would be full after this grant)
            # are the vehicles the waiter depends on.
            if self.occ[w.nxt] < self.capacity[w.nxt] and self.would_fill_cycle(w.cur, w.nxt):
                # Approximate: every occupant of a rail that is already full,
                # plus nxt after grant, on a path that closes the cycle.
                frm = self.rails[w.nxt]["frm"]
                to = self.rails[w.nxt]["to"]
                seen = {to}
                stack = [to]
                while stack:
                    u = stack.pop()
                    for rn, v in self.out_by_node[u]:
                        if rn == w.nxt:
                            continue
                        if self._full_after(rn, w.cur, w.nxt):
                            holders.update(self.occupants.get(rn, ()))
                            if v not in seen:
                                seen.add(v)
                                stack.append(v)
                    if u == frm:
                        break
        return holders

    def _deadlocked(self) -> bool:
        if not self.waiting:
            return False
        if any(self.can_grant(w.cur, w.nxt) for w in self.waiting.values()):
            return False
        holders = self._needed_holders()
        if not holders:
            return False
        waiters = set(self.waiting)
        # A non-waiting occupant (travelling or parked idle) may yet move.
        if not holders.issubset(waiters):
            return False
        return True

    def _describe_wait(self) -> str:
        parts = []
        for w in self.waiting.values():
            occ = ",".join(self.occupants.get(w.nxt, ())) or "-"
            parts.append(
                f"{w.veh} holds={w.cur} waits={w.nxt} "
                f"occ={self.occ[w.nxt]}/{self.capacity[w.nxt]} holders=[{occ}] "
                f"guard={w.guarded}"
            )
        return "; ".join(parts) if parts else "no waiters"

    def _raise_deadlock(self, why: str):
        msg = f"{why}: {self._describe_wait()}"
        self.deadlock = msg
        raise DeadlockError(msg)

    def occupy(self, veh_name: str, rail: str):
        """Place a vehicle on a parked slot (used at t=0).

        Initial placement follows the layout and may fill a cycle; the
        cycle invariant is not applied here. A filled start state is
        reported by ``filled_cycles()`` and is detected as deadlock when
        those vehicles first try to move. Must be yielded from a process.
        """
        if self.holding_rail(veh_name) == rail:
            return
            yield
        if self.holding_rail(veh_name) is not None:
            raise RuntimeError(f"{veh_name} already holds {self.holding_rail(veh_name)}")
        if self.occ[rail] >= self.capacity[rail]:
            raise DeadlockError(
                f"bootstrap cannot place {veh_name} on {rail} "
                f"(occ={self.occ[rail]}/{self.capacity[rail]})"
            )
        self._handoff(veh_name, rail)
        return
        yield

    def filled_cycles(self) -> bool:
        """True if any directed zone cycle is currently at capacity."""
        return self._any_cycle_full()

    def _any_cycle_full(self) -> bool:
        # For every currently full rail, see if its to-node can reach its
        # from-node along other currently full rails.
        for rail, occ in self.occ.items():
            if occ < self.capacity[rail]:
                continue
            frm = self.rails[rail]["frm"]
            to = self.rails[rail]["to"]
            if frm == to:
                return True
            seen = {to}
            stack = [to]
            while stack:
                u = stack.pop()
                if u == frm:
                    return True
                for rn, v in self.out_by_node[u]:
                    if rn == rail or v in seen:
                        continue
                    if self.occ[rn] >= self.capacity[rn]:
                        seen.add(v)
                        stack.append(v)
        return False

    def _acquire(self, veh, nxt: str):
        """Hold current zone until nxt is granted. Yields; returns wait seconds."""
        env = self.env
        veh_name = veh.name
        cur = self.holding_rail(veh_name)
        if cur == nxt:
            return 0.0
            yield
        t0 = env.now
        ev = env.event()
        waiter = _Waiter(veh_name, nxt, cur, ev, t0)
        self.queues[nxt].append(waiter)
        self.waiting[veh_name] = waiter
        self._try_admit()
        if not ev.triggered:
            if cur is None:
                self.n_early_release_violations += 1
            elif self.holding_rail(veh_name) != cur:
                self.n_early_release_violations += 1
            else:
                self.n_hold_while_wait += 1
            if self._deadlocked():
                self._raise_deadlock(f"deadlock while {veh_name} waited for {nxt}")
            yield ev
            if self.holding_rail(veh_name) != nxt:
                self._raise_deadlock(
                    f"{veh_name} woke without holding {nxt} (holds {self.holding_rail(veh_name)})"
                )
        w = env.now - t0
        if w > 1e-12:
            self.n_waits += 1
            self.block_s += w
            veh.free_at += w
            if waiter.guarded:
                self.cycle_guard_wait_s += w
        return w

    def travel_to(self, veh, dest_port: str, layout):
        """Move veh from veh.port to dest_port, holding the current zone while waiting.

        Yields SimPy events. Returns total queueing wait (seconds).
        """
        env = self.env
        block = 0.0
        if veh.port == dest_port:
            rail = layout["ports"][dest_port]["rail"]
            if self.holding_rail(veh.name) != rail:
                w = yield from self._acquire(veh, rail)
                block += w
            return block
            yield
        segs = port_segments(layout, veh.port, dest_port)
        if not segs or not (segments_time(segs) < float("inf")):
            raise RuntimeError(f"no path {veh.port} -> {dest_port}")
        for seg in segs:
            rail = seg["rail"]
            if self.holding_rail(veh.name) != rail:
                held = self.holding_rail(veh.name)
                w = yield from self._acquire(veh, rail)
                block += w
                # After a wait, the previous zone must have been released only
                # once the new zone was granted (handoff invariant).
                if held is not None and self.holding_rail(veh.name) == held:
                    self.n_double_hold_violations += 1
            if seg["time"] > 0:
                yield env.timeout(seg["time"])
        veh.port = dest_port
        return block

    def invariants_ok(self) -> str | None:
        """Return an error string if occupancy / hold tables are inconsistent."""
        held_vehs = list(self.hold.items())
        if len(self.hold) != len(set(self.hold)):
            return "duplicate hold keys"
        total = 0
        for rail, cap in self.capacity.items():
            occ = self.occ[rail]
            people = self.occupants[rail]
            if occ != len(people):
                return f"{rail}: occ {occ} != occupants {len(people)}"
            if occ < 0 or occ > cap:
                return f"{rail}: occupancy {occ} outside [0, {cap}]"
            for v in people:
                if self.hold.get(v) != rail:
                    return f"{v} listed on {rail} but hold={self.hold.get(v)}"
            total += occ
        if total != len(held_vehs):
            return f"sum occupancy {total} != holds {len(held_vehs)}"
        for v in self.waiting:
            if v not in self.hold and self.waiting[v].cur is not None:
                return f"{v} waiting without a hold"
        return None
