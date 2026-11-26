"""Intermediate rail-capacity queueing model.

Each directed rail is a SimPy FIFO resource. Capacity is
max(1, floor(length / (VehicleType.SIZE + MIN_DISTANCE))) from the SMAT2022
workbook (784 mm + 125 mm). A vehicle must obtain a slot before traversing a
rail and keeps the destination rail during load/unload and while parked.

To avoid deadlock on the cyclic bay graph, a vehicle releases its current rail
before waiting for the next rail. It therefore does not occupy the upstream
rail while queued, which understates bumper-to-bumper spillback. This is not a
full ZCU reservation protocol and not a conflict-free router.

Assignment costs still use static shortest-path estimates. Realised pickup and
delivery times include queueing delay.

A separate hold-and-wait model is implemented in amhs.zcusim (--travel zcu).
"""
from __future__ import annotations

import simpy

from amhs.paths import port_segments, rail_capacity, segments_time


class RailNetwork:
    def __init__(self, env: simpy.Environment, rails: dict):
        self.env = env
        self.rails = rails
        self.res = {
            name: simpy.Resource(env, capacity=rail_capacity(r["length"]))
            for name, r in rails.items()
        }
        # veh.name -> (rail_name, request_event)
        self.hold: dict[str, tuple[str, object]] = {}
        self.n_waits = 0
        self.block_s = 0.0

    def holding_rail(self, veh_name: str):
        h = self.hold.get(veh_name)
        return h[0] if h else None

    def occupy(self, veh_name: str, rail: str):
        """Acquire a parked slot (used at t=0). Must be yielded from a process."""
        if self.holding_rail(veh_name) == rail:
            return
            yield  # make this a generator even in the no-op path
        req = self.res[rail].request()
        yield req
        self._release(veh_name)
        self.hold[veh_name] = (rail, req)

    def _release(self, veh_name: str):
        h = self.hold.pop(veh_name, None)
        if h is not None:
            rail, req = h
            self.res[rail].release(req)

    def travel_to(self, veh, dest_port: str, layout):
        """Move veh from veh.port to dest_port along the static shortest path.

        Yields SimPy events. Returns total queueing wait (seconds).
        """
        env = self.env
        block = 0.0
        if veh.port == dest_port:
            # Already at the port; ensure we hold its rail (e.g. same-port job).
            rail = layout["ports"][dest_port]["rail"]
            if self.holding_rail(veh.name) != rail:
                t0 = env.now
                req = self.res[rail].request()
                yield req
                w = env.now - t0
                if w > 1e-12:
                    self.n_waits += 1
                    self.block_s += w
                    block += w
                    veh.free_at += w
                self._release(veh.name)
                self.hold[veh.name] = (rail, req)
            return block
            yield  # pragma: no cover
        segs = port_segments(layout, veh.port, dest_port)
        if not segs or not (segments_time(segs) < float("inf")):
            raise RuntimeError(f"no path {veh.port} -> {dest_port}")
        for seg in segs:
            rail = seg["rail"]
            if self.holding_rail(veh.name) != rail:
                t0 = env.now
                req = self.res[rail].request()
                yield req
                w = env.now - t0
                if w > 1e-12:
                    self.n_waits += 1
                    self.block_s += w
                    block += w
                    veh.free_at += w
                self._release(veh.name)
                self.hold[veh.name] = (rail, req)
            if seg["time"] > 0:
                yield env.timeout(seg["time"])
        veh.port = dest_port
        return block
