#!/usr/bin/env python3
"""FOUP assignment with and without cross-bay lending.

Three travel models are available (--travel):

- static: free-flow shortest-path times, no blocking (the original model).
- rail_capacity: each directed rail is a FIFO resource whose capacity is
  floor(length / (SIZE+MIN_DISTANCE)) from the SMAT2022 vehicle table
  (at least 1). Vehicles queue for a slot, then traverse at free-flow speed.
  A vehicle releases its current rail before waiting for the next, so this
  is not hold-and-wait ZCU and not a conflict-free router. Assignment still
  uses static eta; recorded pickup/delivery times include queueing delay.
- zcu: hold-and-wait zone control. Each directed rail is one zone with the
  same capacity formula. A vehicle keeps its current zone until a slot on
  the next zone is granted. Admission refuses a grant that would fill a
  directed cycle of zones. If a deadlock is detected despite that rule, the
  run fails with DeadlockError. Assignment still uses static eta.
  See amhs/zcusim.py and notes/06-zcu-model.md.

Policies
--------
nearest_idle            Global myopic assignment to a currently idle OHT.
longest_wait            Same assignment, queue served by longest waiting request.
no_lending              Myopic, home-bay vehicles only (no look-ahead, no loan).
lookahead_no_lending    Same look-ahead assignment as the proposal, home bay only.
                        This is the ablation that isolates the lending protocol.
lend_lookahead          Look-ahead over the home bay, plus a contract-net loan
                        when the home bay has no currently idle OHT.
                        Official defaults are unchanged (R=1, L_max=1, λ=40 s,
                        immediate empty return).
nearest_idle_return     Experimental. Same global myopic assignment as
                        nearest_idle, but every delivery is followed by an
                        empty return to the first home stocker.
lend_flex               Experimental LaCNL variant: delayed return, L_max=2,
                        adaptive reserve and λ, soon-arriving demand
                        protection. See notes/10-protocol-variants.md.
qlearn_assign           Experimental prototype Q-learning assignment inspired
                        by Hong, Hwang, and Jang 2022 (assignment only; not a
                        reproduction of their published numbers). See
                        notes/11-hong2022-ql.md and amhs/hong2022_ql.py.

A vehicle may have at most one reserved next job (classic look-ahead). Empty
travel of a reserved job starts from the port at which the current job ends,
and a vehicle never runs two missions concurrently.
"""
from __future__ import annotations

import argparse
import json
import math
import random
import sys
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from pathlib import Path

import simpy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from amhs.layout import get_layout, port_time  # noqa: E402
from amhs.hong2022_ql import HongQLAllocator  # noqa: E402
from amhs.railsim import RailNetwork  # noqa: E402
from amhs.zcusim import DeadlockError, ZCUNetwork  # noqa: E402

# Documented assumptions (not stated in the SMAT2022 Excel):
LOAD_UNLOAD_S = 15.0
RESERVED_IDLE = 1  # lender keeps at least this many currently idle home vehicles
MAX_OUTBOUND_LOANS = 1  # at most one concurrent outbound loan per lender bay
LOOKAHEAD_S = 90.0
LENDING_COST_S = 40.0  # additive assignment penalty when the vehicle is a loan
LOAN_SLACK_S = 60.0
DEFAULT_HORIZON_S = 3600.0
DEFAULT_WARMUP_S = 300.0
DEFAULT_RATE_PER_MIN = 4.0
DEFAULT_POLICIES = (
    "nearest_idle,longest_wait,no_lending,lookahead_no_lending,lend_lookahead"
)
# Experimental lend_flex parameters. Official lend_lookahead does not use these.
FLEX_MAX_OUTBOUND_LOANS = 2
FLEX_RESERVED_IDLE = 1
FLEX_SLACK_IDLE_FOR_ZERO_RESERVE = 3
FLEX_LAMBDA_WAIVE_SURPLUS = 2
FLEX_STAY_S = 90.0
FLEX_DEMAND_LOOKAHEAD_S = 90.0

JURISDICTIONAL = (
    "no_lending",
    "lookahead_no_lending",
    "lend_lookahead",
    "lend_flex",
)


@dataclass
class Vehicle:
    name: str
    home: str
    port: str
    free_at: float = 0.0
    free_port: str = ""
    reserved: int = 0  # 0 = no pending job in the store; 1 = one reserved next job
    processing: bool = False
    loan_from: str | None = None
    loan_deadline: float | None = None
    busy_s: float = 0.0
    jobs: object = None  # deque of reserved/queued missions, set in run()
    wake: object = None

    def __post_init__(self):
        if not self.free_port:
            self.free_port = self.port

    def currently_idle(self, now: float) -> bool:
        return (not self.processing) and self.reserved == 0 and self.free_at <= now + 1e-9


@dataclass
class Request:
    rid: int
    t_arrive: float
    origin: str
    dest: str
    origin_bay: str
    dest_bay: str
    t_assign: float | None = None
    t_pickup: float | None = None
    t_delivery: float | None = None
    t_return: float | None = None
    vehicle: str | None = None
    loaned: bool = False
    lender_bay: str | None = None
    exposed_to_loan: bool = False  # a home vehicle was on an outbound loan at arrival
    block_wait_s: float = 0.0


@dataclass
class Stats:
    decision_s: list = field(default_factory=list)
    loans: int = 0
    loan_attempts: int = 0
    loan_awarded: int = 0
    loans_refused_reserve: int = 0
    loans_refused_queue: int = 0
    return_violations: int = 0
    completed: list = field(default_factory=list)
    rejected: int = 0
    outbound_loans: dict = field(default_factory=lambda: defaultdict(int))
    loan_exposure_events: int = 0
    loan_open: dict = field(default_factory=lambda: defaultdict(list))
    loan_intervals: dict = field(default_factory=lambda: defaultdict(list))


class Coordinator:
    def __init__(self, bay: str, vehicles: list[Vehicle]):
        self.bay = bay
        self.home_vehicles = [v for v in vehicles if v.home == bay]
        self.queue: deque[Request] = deque()


def generate_requests(ports, n, rate_per_min, seed, t0=0.0):
    rng = random.Random(seed)
    by_bay = defaultdict(list)
    stocker = defaultdict(list)
    # ports is filled from CSV in load_tables(), so items() is insertion
    # order, not hash order. Do not sort these lists: rng.choice would
    # change the demand streams.
    for name, p in ports.items():
        if str(p["bay"]).startswith("InterBay"):
            continue
        by_bay[p["bay"]].append(name)
        if p["is_stocker"]:
            stocker[p["bay"]].append(name)
    bays = sorted(by_bay)
    a_side = [b for b in bays if b.startswith("A")]
    b_side = [b for b in bays if b.startswith("B")]
    mean_iat = 60.0 / rate_per_min
    t = t0
    out = []
    for i in range(n):
        t += rng.expovariate(1.0 / mean_iat) if mean_iat > 0 else 0
        u = rng.random()
        if u < 0.40:
            ob, db = rng.choice(a_side), rng.choice(b_side)
            if rng.random() < 0.5:
                ob, db = db, ob
        elif u < 0.70:
            ob = db = rng.choice(bays)
        else:
            ob = rng.choice(bays)
            db = rng.choice([b for b in bays if b != ob])
        o = rng.choice(by_bay[ob])
        if rng.random() < 0.12 and stocker[db]:
            d = rng.choice(stocker[db])
        else:
            d = rng.choice(by_bay[db])
            if d == o and len(by_bay[db]) > 1:
                d = rng.choice([x for x in by_bay[db] if x != o])
        out.append(Request(i, t, o, d, ports[o]["bay"], ports[d]["bay"]))
    return out


class Simulator:
    def __init__(
        self,
        policy: str,
        horizon: float,
        warmup: float,
        rate: float,
        seed: int,
        travel_mode: str = "static",
        layout_dir=None,
        q_weights=None,
    ):
        self.policy = policy
        self.horizon = horizon
        self.warmup = warmup
        self.travel_mode = travel_mode
        layout = get_layout(layout_dir)
        self.layout = layout
        self.rails = layout["rails"]
        self.ports = layout["ports"]
        self.sp = layout["sp"]
        raw_veh = layout["vehicles"]
        ports_by_rail = defaultdict(list)
        for pn, p in self.ports.items():
            ports_by_rail[p["rail"]].append(pn)
        self.vehicles: list[Vehicle] = []
        for rv in raw_veh:
            candidates = ports_by_rail.get(rv["rail"], [])
            if candidates:
                park = min(candidates, key=lambda pn: abs(self.ports[pn]["dist"] - rv["dist"]))
            else:
                # First CSV-insertion port in the home bay; not hash order.
                park = next(pn for pn, p in self.ports.items() if p["bay"] == rv["home"])
            self.vehicles.append(Vehicle(rv["name"], rv["home"], park, free_port=park))
        self.veh_by_name = {v.name: v for v in self.vehicles}
        # Build coordinators in sorted bay-name order. A set of home bays
        # would insert in PYTHONHASHSEED order, and later items()/values()
        # walks would then decide equal loan bids and same-time dispatch.
        # Intra-bay ports (not InterBay*) are included so zero-fleet bays in
        # the full extract can still borrow. On R6 this set equals the six
        # vehicle-home bays, so official walk order is unchanged.
        intra_ports = {
            p["bay"] for p in self.ports.values() if not str(p["bay"]).startswith("InterBay")
        }
        home_bays = sorted(intra_ports | {v.home for v in self.vehicles})
        self.coordinators = {b: Coordinator(b, self.vehicles) for b in home_bays}
        self.hong = None
        if policy == "qlearn_assign":
            self.hong = HongQLAllocator.load(q_weights, rng_seed=seed, trainable=False)
        n_req = int(rate * (horizon / 60.0) * 2) + 50
        self.requests = [r for r in generate_requests(self.ports, n_req, rate, seed) if r.t_arrive <= horizon]
        self.stats = Stats()
        self.env: simpy.Environment | None = None
        self.global_queue: deque[Request] = deque()
        self.network: RailNetwork | None = None
        self.ready: simpy.Event | None = None

    def travel(self, src_port: str, dst_port: str) -> float:
        t = port_time(self.sp, self.rails, self.ports, src_port, dst_port)
        return t if math.isfinite(t) else math.inf

    def eta(self, veh: Vehicle, port: str, now: float) -> float:
        """Earliest arrival at port, starting from where the vehicle will next be free."""
        start_t = max(now, veh.free_at)
        travel = self.travel(veh.free_port, port)
        if not math.isfinite(travel):
            return math.inf
        return start_t + travel

    def assign_cost(self, veh: Vehicle, req: Request, now: float, loan: bool) -> float:
        eta = self.eta(veh, req.origin, now)
        if not math.isfinite(eta):
            return math.inf
        lam = 0.0
        if loan:
            if self.policy == "lend_flex":
                lam = self.lambda_eff(veh.home, now)
            else:
                lam = LENDING_COST_S
        return (eta - req.t_arrive) + lam

    def idle_home(self, bay: str, now: float) -> list[Vehicle]:
        return [v for v in self.coordinators[bay].home_vehicles if v.currently_idle(now)]

    def lookahead_home(self, bay: str, now: float) -> list[Vehicle]:
        out = []
        for v in self.coordinators[bay].home_vehicles:
            if v.loan_from is not None:
                continue
            if v.reserved > 0:
                continue  # already has a reserved next job
            if v.currently_idle(now) or v.free_at <= now + LOOKAHEAD_S:
                out.append(v)
        return out

    def lender_queue_busy(self, bay: str) -> bool:
        return len(self.coordinators[bay].queue) > 0

    def can_lend_from(self, bay: str, now: float) -> list[Vehicle]:
        if self.stats.outbound_loans[bay] >= MAX_OUTBOUND_LOANS:
            return []
        if self.lender_queue_busy(bay):
            return []
        idle = self.idle_home(bay, now)
        if len(idle) - RESERVED_IDLE < 1:
            return []
        return idle

    def reserve_eff(self, bay: str, now: float) -> int:
        idle = self.idle_home(bay, now)
        if len(idle) >= FLEX_SLACK_IDLE_FOR_ZERO_RESERVE:
            return 0
        return FLEX_RESERVED_IDLE

    def lambda_eff(self, bay: str, now: float) -> float:
        idle = self.idle_home(bay, now)
        r = self.reserve_eff(bay, now)
        if len(idle) - r >= FLEX_LAMBDA_WAIVE_SURPLUS:
            return 0.0
        return LENDING_COST_S

    def soon_home_demand(self, bay: str, now: float) -> bool:
        horizon = now + FLEX_DEMAND_LOOKAHEAD_S
        for r in self.requests:
            if r.origin_bay != bay:
                continue
            if now < r.t_arrive <= horizon:
                return True
        return False

    def lookahead_home_flex(self, bay: str, now: float) -> list[Vehicle]:
        # Official look-ahead plus away home vehicles (still on an open loan).
        out = []
        for v in self.coordinators[bay].home_vehicles:
            if v.reserved > 0:
                continue
            if v.currently_idle(now) or v.free_at <= now + LOOKAHEAD_S:
                out.append(v)
        return out

    def flex_idle_away(self, bay: str, now: float) -> list[Vehicle]:
        return [
            v
            for v in self.coordinators[bay].home_vehicles
            if v.loan_from is not None and v.currently_idle(now) and v.reserved == 0
        ]

    def flex_may_lend_new(self, bay: str, now: float) -> bool:
        if self.lender_queue_busy(bay):
            return False
        if self.stats.outbound_loans[bay] >= FLEX_MAX_OUTBOUND_LOANS:
            return False
        idle = self.idle_home(bay, now)
        r = self.reserve_eff(bay, now)
        if len(idle) - r < 1:
            return False
        if self.soon_home_demand(bay, now) and (len(idle) - 1 - r < 1):
            return False
        return True

    def choose(self, req: Request, now: float) -> tuple[Vehicle | None, bool, str | None]:
        t0 = time.perf_counter()
        chosen = None
        is_loan = False
        lender = None
        if self.policy in ("nearest_idle", "longest_wait"):
            cands = [v for v in self.vehicles if v.currently_idle(now)]
            chosen = min(cands, key=lambda v: self.assign_cost(v, req, now, False), default=None)
        elif self.policy == "no_lending":
            cands = self.idle_home(req.origin_bay, now)
            chosen = min(cands, key=lambda v: self.assign_cost(v, req, now, False), default=None)
        elif self.policy == "lookahead_no_lending":
            local = self.lookahead_home(req.origin_bay, now)
            chosen = min(local, key=lambda v: self.assign_cost(v, req, now, False), default=None)
        elif self.policy == "lend_lookahead":
            local = self.lookahead_home(req.origin_bay, now)
            best_local = min(local, key=lambda v: self.assign_cost(v, req, now, False), default=None)
            best_local_cost = self.assign_cost(best_local, req, now, False) if best_local else math.inf
            need_cfp = (best_local is None) or (not any(v.currently_idle(now) for v in local))
            best_bid = None
            best_bid_cost = math.inf
            if need_cfp:
                self.stats.loan_attempts += 1
                # Walk lenders in sorted bay-name order (see __init__).
                # Equal bids use (cost, bay, vehicle name); dict/set hash
                # order is never the decider. Reserve / deadline / lambda
                # / look-ahead cost are unchanged.
                for bay, co in sorted(self.coordinators.items(), key=lambda kv: kv[0]):
                    if bay == req.origin_bay:
                        continue
                    if self.lender_queue_busy(bay):
                        self.stats.loans_refused_queue += 1
                        continue
                    idle = self.idle_home(bay, now)
                    if self.stats.outbound_loans[bay] >= MAX_OUTBOUND_LOANS or len(idle) - RESERVED_IDLE < 1:
                        self.stats.loans_refused_reserve += 1
                        continue
                    bid = min(idle, key=lambda v: (self.assign_cost(v, req, now, True), v.name))
                    cost = self.assign_cost(bid, req, now, True)
                    cand = (cost, bay, bid.name)
                    best = (best_bid_cost, lender or "", best_bid.name if best_bid is not None else "")
                    if best_bid is None or cand < best:
                        best_bid, best_bid_cost, lender = bid, cost, bay
            if best_bid is not None and best_bid_cost < best_local_cost:
                chosen, is_loan, lender = best_bid, True, lender
            else:
                chosen, is_loan, lender = best_local, False, None
        elif self.policy == "nearest_idle_return":
            cands = [v for v in self.vehicles if v.currently_idle(now)]
            chosen = min(cands, key=lambda v: self.assign_cost(v, req, now, False), default=None)
        elif self.policy == "qlearn_assign":
            cands = [
                v
                for v in self.vehicles
                if v.currently_idle(now) or (v.reserved == 0 and v.free_at <= now + LOOKAHEAD_S)
            ]
            if self.hong is None:
                raise RuntimeError("qlearn_assign requires a HongQLAllocator")
            chosen = self.hong.choose(self, cands, req, now)
        elif self.policy == "lend_flex":
            local = self.lookahead_home_flex(req.origin_bay, now)
            best_local = min(local, key=lambda v: self.assign_cost(v, req, now, False), default=None)
            best_local_cost = self.assign_cost(best_local, req, now, False) if best_local else math.inf
            need_cfp = (best_local is None) or (not any(v.currently_idle(now) for v in local if v.loan_from is None))
            best_bid = None
            best_bid_cost = math.inf
            if need_cfp:
                self.stats.loan_attempts += 1
                for bay, co in sorted(self.coordinators.items(), key=lambda kv: kv[0]):
                    if bay == req.origin_bay:
                        continue
                    away = self.flex_idle_away(bay, now)
                    new_ok = self.flex_may_lend_new(bay, now)
                    if not new_ok:
                        if self.lender_queue_busy(bay):
                            self.stats.loans_refused_queue += 1
                        else:
                            self.stats.loans_refused_reserve += 1
                    idle = list(away)
                    if new_ok:
                        idle.extend(self.idle_home(bay, now))
                    if not idle:
                        continue
                    bid = min(idle, key=lambda v: (self.assign_cost(v, req, now, True), v.name))
                    cost = self.assign_cost(bid, req, now, True)
                    cand = (cost, bay, bid.name)
                    best = (best_bid_cost, lender or "", best_bid.name if best_bid is not None else "")
                    if best_bid is None or cand < best:
                        best_bid, best_bid_cost, lender = bid, cost, bay
            if best_bid is not None and best_bid_cost < best_local_cost:
                chosen, is_loan, lender = best_bid, True, lender
            else:
                chosen, is_loan, lender = best_local, False, None
        else:
            raise ValueError(self.policy)
        self.stats.decision_s.append(time.perf_counter() - t0)
        return chosen, is_loan, lender

    def home_return_port(self, veh: Vehicle) -> str:
        # ports is CSV insertion-ordered (stable across hash seeds). First
        # matching stocker, else first home port, keeps the existing rule.
        home_ports = [pn for pn, p in self.ports.items() if p["bay"] == veh.home]
        stk = [pn for pn in home_ports if self.ports[pn]["is_stocker"]]
        return stk[0] if stk else home_ports[0]

    def commit(self, env: simpy.Environment, veh: Vehicle, req: Request, is_loan: bool, lender: str | None):
        now = env.now
        req.t_assign = now
        req.vehicle = veh.name
        req.loaned = is_loan
        req.lender_bay = lender
        empty = self.travel(veh.free_port, req.origin)
        loaded = self.travel(req.origin, req.dest)
        if not (math.isfinite(empty) and math.isfinite(loaded)):
            self.stats.rejected += 1
            return
        wait_free = max(0.0, veh.free_at - now)
        t_pick = now + wait_free + empty
        t_del = t_pick + LOAD_UNLOAD_S + loaded + LOAD_UNLOAD_S
        ret = 0.0
        ret_port = req.dest
        delayed_return = False
        home_return = False
        already_out = veh.loan_from is not None
        if is_loan and self.policy == "lend_flex":
            # Stay at dest after delivery; empty return is on-demand (see vehicle_loop).
            delayed_return = True
            home_port = self.home_return_port(veh)
            home_ret = self.travel(req.dest, home_port)
            if not math.isfinite(home_ret):
                home_ret = 0.0
                home_port = req.dest
            if not already_out:
                self.stats.loans += 1
                self.stats.loan_awarded += 1
                self.stats.outbound_loans[lender] += 1
                self.stats.loan_open[lender].append(now)
            else:
                self.stats.loans += 1
                self.stats.loan_awarded += 1
            veh.loan_from = lender
            veh.loan_deadline = t_del + FLEX_STAY_S + home_ret + LOAN_SLACK_S
            ret = 0.0
            ret_port = req.dest
            job_home_port = home_port
            job_home_ret = home_ret
        elif is_loan:
            ret_port = self.home_return_port(veh)
            ret = self.travel(req.dest, ret_port)
            if not math.isfinite(ret):
                ret = 0.0
                ret_port = req.dest
            self.stats.loans += 1
            self.stats.loan_awarded += 1
            self.stats.outbound_loans[lender] += 1
            self.stats.loan_open[lender].append(now)
            veh.loan_from = lender
            # Deadline covers the loaded trip AND the empty return, plus slack.
            veh.loan_deadline = t_del + ret + LOAN_SLACK_S
            job_home_port = ret_port
            job_home_ret = ret
        elif self.policy == "nearest_idle_return":
            home_return = True
            ret_port = self.home_return_port(veh)
            ret = self.travel(req.dest, ret_port)
            if not math.isfinite(ret):
                ret = 0.0
                ret_port = req.dest
            job_home_port = ret_port
            job_home_ret = ret
        else:
            job_home_port = req.dest
            job_home_ret = 0.0
            if already_out and self.policy == "lend_flex":
                # Home recall: close the open loan at commit.
                old_lender = veh.loan_from
                self.stats.outbound_loans[old_lender] = max(0, self.stats.outbound_loans[old_lender] - 1)
                opened = self.stats.loan_open[old_lender]
                start = opened.pop() if opened else now
                self.stats.loan_intervals[old_lender].append((start, now))
                veh.loan_from = None
                veh.loan_deadline = None
        req.t_pickup = t_pick
        req.t_delivery = t_del
        req.t_return = (t_del + ret) if (is_loan or home_return) and not delayed_return else t_del
        job = {
            "req": req,
            "wait_free": wait_free,
            "empty": empty,
            "loaded": loaded,
            "ret": ret if (is_loan or home_return) and not delayed_return else 0.0,
            "ret_port": ret_port,
            "is_loan": is_loan,
            "lender": lender,
            "start_port": veh.free_port,
            "t_pick": t_pick,
            "t_del": t_del,
            "delayed_return": delayed_return,
            "home_return": home_return,
            "home_port": job_home_port,
            "home_ret": job_home_ret,
        }
        veh.free_at = req.t_return
        veh.free_port = ret_port
        veh.jobs.append(job)
        veh.reserved = len(veh.jobs)
        ev = veh.wake
        if ev is not None and not ev.triggered:
            ev.succeed()

    def vehicle_loop(self, env: simpy.Environment, veh: Vehicle):
        def loop():
            while True:
                while not veh.jobs:
                    if self.policy == "lend_flex" and veh.loan_from is not None:
                        stay_until = env.now + FLEX_STAY_S
                        while env.now < stay_until and not veh.jobs:
                            veh.wake = env.event()
                            remaining = stay_until - env.now
                            timeout = env.timeout(remaining)
                            yield veh.wake | timeout
                        if veh.jobs:
                            break
                        home = self.home_return_port(veh)
                        start_port = veh.port if self.network is not None else veh.free_port
                        ret = self.travel(start_port, home)
                        t_ret0 = env.now
                        if self.network is not None:
                            if home != veh.port:
                                yield from self.network.travel_to(veh, home, self.layout)
                            veh.free_port = veh.port
                        else:
                            if math.isfinite(ret) and ret > 0:
                                yield env.timeout(ret)
                            veh.port = home
                            veh.free_port = home
                        veh.busy_s += env.now - t_ret0
                        veh.free_at = env.now
                        lender = veh.loan_from
                        if env.now > (veh.loan_deadline or 0):
                            self.stats.return_violations += 1
                        if lender is not None:
                            self.stats.outbound_loans[lender] = max(0, self.stats.outbound_loans[lender] - 1)
                            opened = self.stats.loan_open[lender]
                            start = opened.pop() if opened else t_ret0
                            self.stats.loan_intervals[lender].append((start, env.now))
                        veh.loan_from = None
                        veh.loan_deadline = None
                        self.try_dispatch()
                        continue
                    veh.wake = env.event()
                    yield veh.wake
                if not veh.jobs:
                    continue
                job = veh.jobs.popleft()
                veh.reserved = len(veh.jobs)
                veh.processing = True
                req = job["req"]
                # Sit until the reserved start if the previous job has not yet
                # reached veh.free_at as computed at assignment. In the normal
                # chain, the previous job ends at that instant and remain is 0.
                job_t0 = env.now
                block = 0.0
                if self.network is not None:
                    # Refresh the optimistic free instant from the actual start.
                    veh.free_at = env.now + job["empty"] + LOAD_UNLOAD_S + job["loaded"] + LOAD_UNLOAD_S + job["ret"]
                    bw = yield from self.network.travel_to(veh, req.origin, self.layout)
                    block += bw
                    req.t_pickup = env.now
                    if self.hong is not None and self.hong.trainable:
                        self.hong.observe_pickup(req.rid, req.t_pickup - req.t_arrive)
                    yield env.timeout(LOAD_UNLOAD_S)
                    bw = yield from self.network.travel_to(veh, req.dest, self.layout)
                    block += bw
                    yield env.timeout(LOAD_UNLOAD_S)
                    req.t_delivery = env.now
                    if job.get("home_return") and job["ret_port"] != veh.port:
                        bw = yield from self.network.travel_to(veh, job["ret_port"], self.layout)
                        block += bw
                    if job["is_loan"] and not job.get("delayed_return"):
                        if job["ret_port"] != veh.port:
                            bw = yield from self.network.travel_to(veh, job["ret_port"], self.layout)
                            block += bw
                        if env.now > (veh.loan_deadline or 0):
                            if req.t_arrive >= self.warmup:
                                self.stats.return_violations += 1
                        lender = job["lender"]
                        self.stats.outbound_loans[lender] = max(0, self.stats.outbound_loans[lender] - 1)
                        opened = self.stats.loan_open[lender]
                        start = opened.pop() if opened else req.t_assign
                        self.stats.loan_intervals[lender].append((start, env.now))
                        veh.loan_from = None
                        veh.loan_deadline = None
                    req.t_return = env.now
                    req.block_wait_s = block
                    veh.free_at = env.now
                    veh.free_port = veh.port
                    veh.busy_s += env.now - job_t0
                else:
                    remain = max(0.0, (req.t_assign + job["wait_free"]) - env.now)
                    if remain > 0:
                        yield env.timeout(remain)
                    yield env.timeout(job["empty"])
                    yield env.timeout(LOAD_UNLOAD_S)
                    if self.hong is not None and self.hong.trainable:
                        # Static pickup matches the commit instant t_pick.
                        if req.t_pickup is not None:
                            self.hong.observe_pickup(req.rid, req.t_pickup - req.t_arrive)
                    yield env.timeout(job["loaded"])
                    yield env.timeout(LOAD_UNLOAD_S)
                    veh.port = req.dest
                    veh.busy_s += job["t_del"] - req.t_assign
                    if job.get("home_return") or (job["is_loan"] and not job.get("delayed_return")):
                        if job["ret"] > 0:
                            yield env.timeout(job["ret"])
                            veh.busy_s += job["ret"]
                        veh.port = job["ret_port"]
                    if job["is_loan"] and not job.get("delayed_return"):
                        if env.now > (veh.loan_deadline or 0):
                            if req.t_arrive >= self.warmup:
                                self.stats.return_violations += 1
                        lender = job["lender"]
                        self.stats.outbound_loans[lender] = max(0, self.stats.outbound_loans[lender] - 1)
                        opened = self.stats.loan_open[lender]
                        start = opened.pop() if opened else req.t_assign
                        self.stats.loan_intervals[lender].append((start, env.now))
                        veh.loan_from = None
                        veh.loan_deadline = None
                veh.processing = False
                if req.t_arrive >= self.warmup and req.t_arrive <= self.horizon:
                    # Count in-window arrivals that finished (even after horizon).
                    if req.t_delivery is not None and env.now >= req.t_delivery - 1e-9:
                        self.stats.completed.append(req)
                self.try_dispatch()

        return loop()

    def enqueue(self, req: Request):
        if self.stats.outbound_loans[req.origin_bay] > 0:
            req.exposed_to_loan = True
            self.stats.loan_exposure_events += 1
        if self.policy in JURISDICTIONAL:
            self.coordinators[req.origin_bay].queue.append(req)
        else:
            self.global_queue.append(req)

    def try_dispatch(self):
        env = self.env
        if self.policy in JURISDICTIONAL:
            progressed = True
            while progressed:
                progressed = False
                # Serve bay queues in sorted bay-name order so simultaneous
                # assignments do not depend on PYTHONHASHSEED dict order.
                for _bay, co in sorted(self.coordinators.items(), key=lambda kv: kv[0]):
                    if not co.queue:
                        continue
                    req = co.queue[0]
                    veh, loan, lender = self.choose(req, env.now)
                    if veh is None:
                        continue
                    co.queue.popleft()
                    self.commit(env, veh, req, loan, lender)
                    progressed = True
            return
        while True:
            if not self.global_queue:
                return
            if self.policy == "longest_wait":
                req = min(self.global_queue, key=lambda r: r.t_arrive)
            else:
                req = self.global_queue[0]
            veh, loan, lender = self.choose(req, env.now)
            if veh is None:
                return
            if self.policy == "longest_wait":
                self.global_queue.remove(req)
            else:
                self.global_queue.popleft()
            self.commit(env, veh, req, loan, lender)

    def _bootstrap_rails(self):
        for v in self.vehicles:
            yield from self.network.occupy(v.name, self.ports[v.port]["rail"])
        self._zcu_filled_at_start = bool(
            getattr(self.network, "filled_cycles", lambda: False)()
        )
        if self.ready is not None and not self.ready.triggered:
            self.ready.succeed()

    def arrival_proc(self, env):
        if self.ready is not None and not self.ready.triggered:
            yield self.ready
        for req in self.requests:
            delay = req.t_arrive - env.now
            if delay > 0:
                yield env.timeout(delay)
            self.enqueue(req)
            self.try_dispatch()

    def run(self) -> dict:
        self.env = simpy.Environment()
        self.ready = self.env.event()
        if self.travel_mode == "rail_capacity":
            self.network = RailNetwork(self.env, self.rails)
            self.env.process(self._bootstrap_rails())
        elif self.travel_mode == "zcu":
            self.network = ZCUNetwork(self.env, self.rails)
            self.env.process(self._bootstrap_rails())
        else:
            self.ready.succeed()
        for v in self.vehicles:
            v.jobs = deque()
            v.wake = None
            v.reserved = 0
            self.env.process(self.vehicle_loop(self.env, v))
        self.env.process(self.arrival_proc(self.env))
        # Drain reserved returns past the horizon (longer under congestion).
        drain = 1800.0 if self.travel_mode == "static" else 3600.0
        self._deadlock_error = None
        try:
            self.env.run(until=self.horizon + drain)
        except DeadlockError as exc:
            self._deadlock_error = str(exc)
            print(f"DEADLOCK ({self.policy}, {self.travel_mode}): {exc}", flush=True)
        if self.travel_mode == "zcu" and self.network is not None:
            inv = self.network.invariants_ok()
            if inv is not None:
                raise RuntimeError(f"ZCU invariant violated: {inv}")
        comps = [r for r in self.stats.completed if r.t_delivery is not None]
        arrived = [r for r in self.requests if self.warmup <= r.t_arrive <= self.horizon]
        unfinished = [
            r for r in arrived if r.t_delivery is None or r.rid not in {c.rid for c in comps}
        ]

        def mean(xs):
            return sum(xs) / len(xs) if xs else float("nan")

        def overlap(a0, a1, b0, b1):
            lo, hi = max(a0, b0), min(a1, b1)
            return max(0.0, hi - lo)

        pickup = [r.t_pickup - r.t_arrive for r in comps if r.t_pickup is not None]
        delivery = [r.t_delivery - r.t_arrive for r in comps]
        assign_wait = [r.t_assign - r.t_arrive for r in comps if r.t_assign is not None]
        # Overlap between a request's waiting interval and outbound loans from its origin bay.
        # This is closer to "harm while a vehicle is away" than exposed-vs-unexposed pickup,
        # which is confounded because loans are only issued when the lender has surplus idle OHTs.
        loan_overlap = []
        n_overlap = 0
        for r in comps:
            if r.t_assign is None:
                continue
            ov = 0.0
            for a, b in self.stats.loan_intervals.get(r.origin_bay, ()):
                ov += overlap(r.t_arrive, r.t_assign, a, b)
            if ov > 1e-9:
                n_overlap += 1
            loan_overlap.append(ov)
        exposed = [r for r in comps if r.exposed_to_loan]
        unexposed = [r for r in comps if not r.exposed_to_loan]
        exp_pick = [r.t_pickup - r.t_arrive for r in exposed if r.t_pickup is not None]
        unexp_pick = [r.t_pickup - r.t_arrive for r in unexposed if r.t_pickup is not None]
        extra_wait = (
            (mean(exp_pick) - mean(unexp_pick))
            if (exp_pick and unexp_pick)
            else float("nan")
        )
        pickup_by_bay = {}
        n_by_bay = {}
        for r in comps:
            if r.t_pickup is None:
                continue
            pickup_by_bay.setdefault(r.origin_bay, []).append(r.t_pickup - r.t_arrive)
        n_by_bay = {b: len(vs) for b, vs in pickup_by_bay.items()}
        pickup_by_bay = {b: mean(vs) for b, vs in pickup_by_bay.items()}
        util = {}
        denom = max(1e-9, self.horizon - self.warmup)
        for v in self.vehicles:
            util.setdefault(v.home, []).append(min(1.0, v.busy_s / denom))
        bay_util = {b: mean(vs) for b, vs in util.items()}
        if bay_util:
            mu = mean(list(bay_util.values()))
            bal = math.sqrt(mean([(x - mu) ** 2 for x in bay_util.values()]))
        else:
            bal = float("nan")
        return {
            "policy": self.policy,
            "horizon_s": self.horizon,
            "warmup_s": self.warmup,
            "n_requests_in_window": len(arrived),
            "n_completed_after_warmup": len(comps),
            "n_unfinished_in_window": len(unfinished),
            "mean_pickup_s": mean(pickup),
            "mean_delivery_s": mean(delivery),
            "p95_delivery_s": (
                sorted(delivery)[int(0.95 * (len(delivery) - 1))] if delivery else float("nan")
            ),
            "bay_util": bay_util,
            "util_balance_std": bal,
            "loan_count": self.stats.loans,
            "loan_attempts": self.stats.loan_attempts,
            "return_violations": self.stats.return_violations,
            "n_exposed_to_loan": len(exposed),
            "mean_pickup_exposed_s": mean(exp_pick),
            "mean_pickup_unexposed_s": mean(unexp_pick),
            "lender_extra_wait_s": extra_wait,
            "mean_assign_wait_s": mean(assign_wait),
            "n_waited_during_outbound_loan": n_overlap,
            "mean_loan_overlap_wait_s": mean(loan_overlap),
            "pickup_by_origin_bay": pickup_by_bay,
            "n_by_origin_bay": n_by_bay,
            "mean_decision_ms": mean(self.stats.decision_s) * 1000.0,
            "n_decisions": len(self.stats.decision_s),
            "unreachable_rejected": self.stats.rejected,
            "travel_model": (
                "static_shortest_path_no_blocking"
                if self.travel_mode == "static"
                else (
                    "zcu_hold_and_wait_one_rail_zones"
                    if self.travel_mode == "zcu"
                    else "rail_capacity_queueing_no_hold_and_wait"
                )
            ),
            "mean_block_wait_s": mean([r.block_wait_s for r in comps]),
            "n_rail_waits": (self.network.n_waits if self.network else 0),
            "total_block_s": (self.network.block_s if self.network else 0.0),
            "n_cycle_guard": (
                getattr(self.network, "n_cycle_guard", 0) if self.network else 0
            ),
            "cycle_guard_wait_s": (
                getattr(self.network, "cycle_guard_wait_s", 0.0) if self.network else 0.0
            ),
            "n_hold_while_wait": (
                getattr(self.network, "n_hold_while_wait", 0) if self.network else 0
            ),
            "n_early_release_violations": (
                getattr(self.network, "n_early_release_violations", 0) if self.network else 0
            ),
            "n_double_hold_violations": (
                getattr(self.network, "n_double_hold_violations", 0) if self.network else 0
            ),
            "zcu_invariants_ok": (
                True
                if self.travel_mode != "zcu" or self.network is None
                else self.network.invariants_ok() is None
            ),
            "deadlock": bool(self._deadlock_error),
            "deadlock_detail": self._deadlock_error or "",
            "filled_cycle_at_start": bool(getattr(self, "_zcu_filled_at_start", False)),
        }


def fmt(x):
    if isinstance(x, float):
        return "nan" if math.isnan(x) else f"{x:.3f}"
    return str(x)


def run_one(
    policy: str,
    horizon: float,
    warmup: float,
    rate: float,
    seed: int,
    travel_mode: str = "static",
    layout_dir=None,
    q_weights=None,
) -> dict:
    sim = Simulator(
        policy,
        horizon,
        warmup,
        rate,
        seed,
        travel_mode=travel_mode,
        layout_dir=layout_dir,
        q_weights=q_weights,
    )
    t0 = time.perf_counter()
    row = sim.run()
    row["wall_s"] = time.perf_counter() - t0
    row["rate_per_min"] = rate
    row["seed"] = seed
    row["travel_mode"] = travel_mode
    row["layout_dir"] = str(sim.layout.get("dir", ""))
    return row


def write_table(rows, path: Path, cols):
    lines = ["\t".join(cols)]
    for r in rows:
        lines.append("\t".join(fmt(r[c]) if not isinstance(r.get(c), str) else str(r[c]) for c in cols))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--horizon", type=float, default=DEFAULT_HORIZON_S)
    ap.add_argument("--warmup", type=float, default=DEFAULT_WARMUP_S)
    ap.add_argument("--rate", type=float, default=DEFAULT_RATE_PER_MIN, help="requests per minute")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--policies", default=DEFAULT_POLICIES)
    ap.add_argument("--out-prefix", default="skeleton_metrics")
    ap.add_argument("--travel", choices=("static", "rail_capacity", "zcu"), default="static")
    ap.add_argument(
        "--layout-dir",
        default=None,
        help="Layout directory (default: data/reduced, the official R6 extract).",
    )
    ap.add_argument(
        "--q-weights",
        default=None,
        help="Optional JSON weights for qlearn_assign (prototype; unofficial).",
    )
    args = ap.parse_args()
    policies = [p.strip() for p in args.policies.split(",") if p.strip()]
    rows = []
    for p in policies:
        row = run_one(
            p,
            args.horizon,
            args.warmup,
            args.rate,
            args.seed,
            travel_mode=args.travel,
            layout_dir=args.layout_dir,
            q_weights=args.q_weights,
        )
        rows.append(row)
        print("=" * 60)
        for k, v in row.items():
            print(f"{k}: {v if not isinstance(v, float) else fmt(v)}")
        if row.get("deadlock"):
            print("DEADLOCK: run failed clearly; see deadlock_detail.", flush=True)
    out_dir = ROOT / "results"
    out_dir.mkdir(exist_ok=True)
    prefix = args.out_prefix
    (out_dir / f"{prefix}.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    cols = [
        "policy",
        "rate_per_min",
        "seed",
        "n_requests_in_window",
        "n_completed_after_warmup",
        "n_unfinished_in_window",
        "mean_pickup_s",
        "mean_delivery_s",
        "util_balance_std",
        "loan_count",
        "return_violations",
        "n_exposed_to_loan",
        "mean_pickup_exposed_s",
        "mean_pickup_unexposed_s",
        "lender_extra_wait_s",
        "n_waited_during_outbound_loan",
        "mean_loan_overlap_wait_s",
        "mean_decision_ms",
        "mean_block_wait_s",
        "n_rail_waits",
        "n_cycle_guard",
        "cycle_guard_wait_s",
        "n_hold_while_wait",
        "n_early_release_violations",
        "deadlock",
        "travel_model",
        "wall_s",
    ]
    write_table(rows, out_dir / f"{prefix}.tsv", cols)
    print("\nTABLE")
    print((out_dir / f"{prefix}.tsv").read_text(encoding="utf-8"))
    print("wrote", out_dir / f"{prefix}.json")
    if any(r.get("deadlock") for r in rows):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
