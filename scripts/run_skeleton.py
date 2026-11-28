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
lend_demand             Experimental. Demand-driven empty return with home
                        recall/reserve. Not official LaCNL and not lend_flex.
                        See notes/12-protocol-improve.md.
lend_demand_rigid       Matched rigid sibling of lend_demand: same bid, adaptive
                        lambda/reserve, loan trigger, and no L_max cap; the
                        intended sole difference is a mandatory empty return
                        after each loaned delivery. Defaults of lend_demand
                        and lend_lookahead are not changed.
lend_demand_nf          Demand-driven stay/recall with future FOUP-request
                        lookahead disabled. Soon-free vehicle ETAs (residual
                        work within T_la) remain enabled.
lend_demand_r           Demand-driven stay/recall; future FOUP-request
                        lookahead is used for reserve R_eff only, not for
                        shortage/recall n_k. Soon-free ETAs remain enabled.
                        Official lend_demand defaults are unchanged.
lend_demand_c           Demand-driven stay/recall; future FOUP-request
                        lookahead is used for shortage/recall n_k only, not
                        for reserve R_eff. Soon-free ETAs remain enabled.
                        Official lend_demand defaults are unchanged.
lend_demand_pr          Demand-driven stay/recall (DD-PR): same lookahead
                        use as lend_demand, but n_k deducts already-commanded
                        recalls expected to become available within T_la and
                        not yet reserved for another request. Official
                        lend_demand defaults are unchanged.
shared_lookahead        Shared-fleet look-ahead (SL): factory-wide assignment
                        over currently idle and soon-free unreserved vehicles,
                        same expected pickup-time cost as LaCNL, with no
                        home-bay, loan, or recall restrictions. Not NIV
                        (NIV considers currently idle vehicles only).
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
import hashlib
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

# Experimental lend_demand parameters. Official lend_lookahead does not use these.
# Return is commanded only when the home bay would otherwise go short.
DEMAND_LAMBDA_S = 20.0
DEMAND_LAMBDA_WAIVE_SURPLUS = 2
DEMAND_RESERVED_IDLE = 1
DEMAND_SOON_S = 90.0

JURISDICTIONAL = (
    "no_lending",
    "lookahead_no_lending",
    "lend_lookahead",
    "lend_flex",
    "lend_demand",
    "lend_demand_rigid",
    "lend_demand_nf",
    "lend_demand_r",
    "lend_demand_c",
    "lend_demand_pr",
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
    recalled: bool = False  # lend_demand: home has commanded a return
    recall_cmd_id: int | None = None
    recall_cmd_final: str | None = None  # "empty" or "loaded" once a deadline is armed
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
    return_violation_events: list = field(default_factory=list)
    n_commanded_recalls: int = 0
    n_loaded_recalls: int = 0
    n_empty_returns_cmd: int = 0
    n_deadline_cmd_loaded: int = 0
    n_deadline_cmd_empty: int = 0
    n_late_loaded_planned: int = 0
    n_late_loaded_actual: int = 0
    n_late_empty_actual: int = 0
    n_loaded_opportunistic: int = 0
    n_recall_converted: int = 0
    n_recall_cmd_seq: int = 0
    deadline_cmds: dict = field(default_factory=dict)  # audit log only; not an official counter
    late_overshoots: list = field(default_factory=list)
    empty_to_pickup_s: float = 0.0
    loaded_travel_s: float = 0.0
    empty_return_s: float = 0.0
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


HOTSPOT_A = ("A1", "A2", "A3")
HOTSPOT_B = ("B1", "B2", "B3")
HOTSPOT_SWITCH_S = 1800.0
HOTSPOT_SHARE_HIGH = 0.35
HOTSPOT_SHARE_LOW = 0.05


def generate_hotspot_requests(
    ports, n, rate_per_min, seed, t0=0.0, switch_s=HOTSPOT_SWITCH_S, fixed=None
):
    """Synthetic origin-hotspot streams. Total rate is unchanged; only the
    origin-bay distribution changes at switch_s unless fixed is set. Not real fab demand.

    Phase 1 (t < switch_s): A1-A3 share 35% of origins, B1-B3 share 5%,
    remaining intra-bays share 60%. Phase 2 swaps the A and B shares.
    If fixed is "A", the Phase-1 shares never swap; if "B", the Phase-2
    (reversed) shares are used for the whole horizon. Destination draws
    follow the same intra / cross-row / other and stocker probabilities as
    generate_requests (0.30 same bay, 0.40 opposite row, 0.30 other bay;
    0.12 stocker dest).
    """
    rng = random.Random(seed)
    by_bay = defaultdict(list)
    stocker = defaultdict(list)
    for name, p in ports.items():
        if str(p["bay"]).startswith("InterBay"):
            continue
        by_bay[p["bay"]].append(name)
        if p["is_stocker"]:
            stocker[p["bay"]].append(name)
    bays = sorted(by_bay)
    a_side = [b for b in bays if b.startswith("A")]
    b_side = [b for b in bays if b.startswith("B")]
    group_a = [b for b in HOTSPOT_A if b in by_bay]
    group_b = [b for b in HOTSPOT_B if b in by_bay]
    other = [b for b in bays if b not in set(HOTSPOT_A) | set(HOTSPOT_B)]
    if not group_a or not group_b or not other:
        raise ValueError("hotspot origin groups are missing in this layout")
    mean_iat = 60.0 / rate_per_min
    t = t0
    out = []

    def draw_origin(now):
        # fixed="A": always A-high/B-low; fixed="B": always B-high/A-low.
        if fixed not in (None, "A", "B"):
            raise ValueError(f"unknown hotspot fixed mode {fixed}")
        a_high = fixed == "A" or (fixed is None and now < switch_s)
        if a_high:
            weights = ((group_a, HOTSPOT_SHARE_HIGH), (group_b, HOTSPOT_SHARE_LOW), (other, 1.0 - HOTSPOT_SHARE_HIGH - HOTSPOT_SHARE_LOW))
        else:
            weights = ((group_b, HOTSPOT_SHARE_HIGH), (group_a, HOTSPOT_SHARE_LOW), (other, 1.0 - HOTSPOT_SHARE_HIGH - HOTSPOT_SHARE_LOW))
        u = rng.random()
        acc = 0.0
        for group, w in weights:
            acc += w
            if u < acc:
                return rng.choice(group)
        return rng.choice(weights[-1][0])

    for i in range(n):
        t += rng.expovariate(1.0 / mean_iat) if mean_iat > 0 else 0
        ob = draw_origin(t)
        u = rng.random()
        if u < 0.30:
            db = ob
        elif u < 0.70:
            side = b_side if ob.startswith("A") else a_side
            db = rng.choice(side) if side else rng.choice([b for b in bays if b != ob])
        else:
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
        requests=None,
        request_mode: str = "default",
        hotspot_switch_s: float = HOTSPOT_SWITCH_S,
        future_request_frac: float = 1.0,
    ):
        self.policy = policy
        self.horizon = horizon
        self.warmup = warmup
        self.seed = seed
        self.travel_mode = travel_mode
        self.request_mode = request_mode
        self.hotspot_switch_s = hotspot_switch_s
        self.future_request_frac = float(future_request_frac)
        self.hotspot_log: list = []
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
        if requests is not None:
            self.requests = list(requests)
        elif request_mode == "hotspot":
            self.requests = [
                r
                for r in generate_hotspot_requests(
                    self.ports, n_req, rate, seed, switch_s=hotspot_switch_s
                )
                if r.t_arrive <= horizon
            ]
        elif request_mode == "hotspot_fixed_a":
            self.requests = [
                r
                for r in generate_hotspot_requests(
                    self.ports, n_req, rate, seed, switch_s=hotspot_switch_s, fixed="A"
                )
                if r.t_arrive <= horizon
            ]
        elif request_mode == "hotspot_fixed_b":
            self.requests = [
                r
                for r in generate_hotspot_requests(
                    self.ports, n_req, rate, seed, switch_s=hotspot_switch_s, fixed="B"
                )
                if r.t_arrive <= horizon
            ]
        elif request_mode == "default":
            self.requests = [r for r in generate_requests(self.ports, n_req, rate, seed) if r.t_arrive <= horizon]
        else:
            raise ValueError(f"unknown request_mode {request_mode}")
        self.requests_by_origin: dict[str, list[Request]] = defaultdict(list)
        self.preview_by_origin: dict[str, list[Request]] = defaultdict(list)
        for r in self.requests:
            self.requests_by_origin[r.origin_bay].append(r)
            if self._request_is_previewable(r):
                self.preview_by_origin[r.origin_bay].append(r)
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
            elif self._demand_family():
                lam = self.demand_lambda(veh.home, now)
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

    def _request_is_previewable(self, req: Request) -> bool:
        """Whether this not-yet-arrived request may inform reserve/recall.
        Actual jobs are never deleted; only the preview subset is thinned.
        frac=1.0 keeps every request (official behavior). The rule is a
        SHA-256 test on (seed, rid) and does not use the demand-stream RNG.
        """
        frac = self.future_request_frac
        if frac >= 1.0 - 1e-15:
            return True
        if frac <= 0.0:
            return False
        h = hashlib.sha256(f"{self.seed}:{req.rid}:future_preview".encode()).digest()
        u = int.from_bytes(h[:8], "little") / float(2**64)
        return u < frac

    def soon_home_demand_horizon(self, bay: str, now: float, horizon_s: float) -> bool:
        for r in self.preview_by_origin.get(bay, ()):
            if now < r.t_arrive <= now + horizon_s:
                return True
            if r.t_arrive > now + horizon_s:
                break
        return False

    def _demand_family(self) -> bool:
        return self.policy in (
            "lend_demand",
            "lend_demand_rigid",
            "lend_demand_nf",
            "lend_demand_r",
            "lend_demand_c",
            "lend_demand_pr",
        )

    def _demand_stay(self) -> bool:
        # Stay abroad until the home bay would otherwise go short.
        return self.policy in (
            "lend_demand",
            "lend_demand_nf",
            "lend_demand_r",
            "lend_demand_c",
            "lend_demand_pr",
        )

    def _uses_future_requests(self) -> bool:
        # Backward-compatible alias: both reserve and recall (not DD-NF).
        return self._uses_future_for_reserve() and self._uses_future_for_recall()

    def _uses_future_for_reserve(self) -> bool:
        # DD and matched rigid, and DD-R: future requests inform R_eff.
        return self.policy in ("lend_demand", "lend_demand_rigid", "lend_demand_r", "lend_demand_pr")

    def _uses_future_for_recall(self) -> bool:
        # DD and matched rigid, and DD-C: future requests inform n_k.
        return self.policy in ("lend_demand", "lend_demand_rigid", "lend_demand_c", "lend_demand_pr")

    def demand_at_home_idle(self, bay: str, now: float) -> list[Vehicle]:
        return [
            v
            for v in self.coordinators[bay].home_vehicles
            if v.loan_from is None and not v.recalled and v.currently_idle(now)
        ]

    def demand_at_home_soon(self, bay: str, now: float) -> list[Vehicle]:
        out = []
        for v in self.coordinators[bay].home_vehicles:
            if v.loan_from is not None or v.recalled:
                continue
            if v.reserved > 0:
                continue
            if v.currently_idle(now) or v.free_at <= now + DEMAND_SOON_S:
                out.append(v)
        return out

    def demand_idle_away(self, bay: str, now: float) -> list[Vehicle]:
        return [
            v
            for v in self.coordinators[bay].home_vehicles
            if v.loan_from is not None
            and not v.recalled
            and v.currently_idle(now)
            and v.reserved == 0
        ]

    def demand_home_is_short(self, bay: str, now: float) -> bool:
        return self.demand_n_to_recall(bay, now) > 0

    def demand_n_to_recall(self, bay: str, now: float) -> int:
        queue_n = len(self.coordinators[bay].queue)
        at_soon = len(self.demand_at_home_soon(bay, now))
        at_idle = len(self.demand_at_home_idle(bay, now))
        need = 0
        if queue_n > at_soon:
            need = max(need, queue_n - at_soon)
        if queue_n > 0 and at_idle == 0:
            need = max(need, 1)
        if (
            at_idle == 0
            and at_soon == 0
            and self._uses_future_for_recall()
            and self.soon_home_demand_horizon(bay, now, DEMAND_SOON_S)
        ):
            need = max(need, 1)
        if self.policy == "lend_demand_pr" and need > 0:
            need = max(0, need - self.demand_pending_recall_credit(bay, now))
        return need

    def demand_pending_recall_credit(self, bay: str, now: float) -> int:
        """a_k(t): already-commanded recalls expected to become available
        within the T_la service window and not yet reserved for another
        request. Used only by lend_demand_pr; official n_k is unchanged.
        """
        home_vehicles = self.coordinators[bay].home_vehicles
        if not home_vehicles:
            return 0
        home_port = self.home_return_port(home_vehicles[0])
        n = 0
        for v in home_vehicles:
            if not v.recalled:
                continue
            if v.reserved > 0:
                continue
            # Mid-return: current port. Otherwise the last free port.
            src = v.port if v.processing else (v.free_port or v.port)
            try:
                travel = self.travel(src, home_port)
            except Exception:
                travel = math.inf
            eta = now + (travel if math.isfinite(travel) else 0.0)
            if eta <= now + DEMAND_SOON_S + 1e-9:
                n += 1
        return n

    def demand_lambda(self, bay: str, now: float) -> float:
        idle = self.demand_at_home_idle(bay, now)
        if len(idle) >= DEMAND_LAMBDA_WAIVE_SURPLUS:
            return 0.0
        return DEMAND_LAMBDA_S

    def demand_reserve(self, bay: str, now: float) -> int:
        if self.lender_queue_busy(bay) or (
            self._uses_future_for_reserve()
            and self.soon_home_demand_horizon(bay, now, DEMAND_SOON_S)
        ):
            return DEMAND_RESERVED_IDLE
        return 0

    def demand_may_lend_new(self, bay: str, now: float) -> bool:
        # No L_max cap: jurisdiction is reserve + recall, not a one-loan lock.
        if self.demand_home_is_short(bay, now):
            return False
        idle = self.demand_at_home_idle(bay, now)
        r = self.demand_reserve(bay, now)
        if len(idle) - r < 1:
            return False
        return True

    def demand_lookahead_home(self, bay: str, now: float) -> list[Vehicle]:
        out = []
        for v in self.coordinators[bay].home_vehicles:
            if v.reserved > 0:
                continue
            if v.currently_idle(now) or v.free_at <= now + LOOKAHEAD_S:
                out.append(v)
        return out

    def _log_arm_deadline(self, cmd_id, veh, t_arm, deadline, family, job_t_arrive=None, t_return_start=None):
        """Side-effect-free window audit. Does not change official counters."""
        if cmd_id is None:
            return
        self.stats.deadline_cmds[cmd_id] = {
            "cmd_id": cmd_id,
            "vehicle": veh.name,
            "home": veh.home,
            "family": family,
            "t_arm": float(t_arm),
            "deadline": None if deadline is None else float(deadline),
            "checked": False,
            "t_check": None,
            "kind": None,
            "t_pick": None,
            "late_any": False,
            "late_official": False,
            "job_t_arrive": None if job_t_arrive is None else float(job_t_arrive),
            "t_return_start": None if t_return_start is None else float(t_return_start),
        }

    def _log_check_deadline(self, cmd_id, t_check, kind, late_any, late_official, t_pick=None):
        """Side-effect-free window audit. Does not change official counters."""
        rec = self.stats.deadline_cmds.get(cmd_id)
        if rec is None or rec["checked"]:
            return
        rec["checked"] = True
        rec["t_check"] = float(t_check)
        rec["kind"] = kind
        rec["late_any"] = bool(late_any)
        rec["late_official"] = bool(late_official)
        if t_pick is not None:
            rec["t_pick"] = float(t_pick)

    def _summarize_deadline_window(self):
        warmup = self.warmup
        recs = list(self.stats.deadline_cmds.values())
        n_cmd = len(recs)
        n_checked = sum(1 for r in recs if r["checked"])
        n_unchecked = n_cmd - n_checked
        n_armed_warmup = sum(1 for r in recs if r["t_arm"] < warmup - 1e-9)
        n_armed_after = n_cmd - n_armed_warmup
        n_converted = sum(1 for r in recs if r.get("kind") == "loaded")
        n_empty_final = sum(1 for r in recs if r.get("kind") == "empty")
        late_official = sum(1 for r in recs if r["late_official"])
        late_any = sum(1 for r in recs if r["late_any"])
        # Warmup-armed and checked late before warmup: official denom includes, numerator drops.
        n_wu_arm_wu_late = sum(
            1
            for r in recs
            if r["t_arm"] < warmup - 1e-9
            and r["checked"]
            and r["t_check"] is not None
            and r["t_check"] < warmup - 1e-9
            and r["late_any"]
        )
        n_wu_arm_post_late = sum(
            1
            for r in recs
            if r["t_arm"] < warmup - 1e-9
            and r["checked"]
            and r["t_check"] is not None
            and r["t_check"] >= warmup - 1e-9
            and r["late_any"]
        )
        # Rule A: include every armed command (unchecked stay in the denom) and every late check, including warmup.
        rule_all = {"cmd": n_cmd, "late": late_any, "unchecked": n_unchecked}
        # Rule B: only commands armed at or after warmup, tracked through the check (unchecked stay in the denom).
        after = [r for r in recs if r["t_arm"] >= warmup - 1e-9]
        rule_armed_after = {
            "cmd": len(after),
            "late": sum(1 for r in after if r["late_any"]),
            "unchecked": sum(1 for r in after if not r["checked"]),
        }
        # Rule C: denominator is commands whose check instant falls in the same scoring window (at/after warmup).
        in_win = [
            r
            for r in recs
            if r["checked"] and r["t_check"] is not None and r["t_check"] >= warmup - 1e-9
        ]
        rule_check_window = {
            "cmd": len(in_win),
            "late": sum(1 for r in in_win if r["late_any"]),
            "unchecked": n_unchecked,
        }
        # Converted-subset rates under each rule (loaded final class only).
        def conv(recs_):
            c = [r for r in recs_ if r.get("kind") == "loaded"]
            return {
                "cmd": len(c),
                "late": sum(1 for r in c if r["late_any"]),
            }
        return {
            "n_cmd": n_cmd,
            "n_checked": n_checked,
            "n_unchecked": n_unchecked,
            "n_armed_warmup": n_armed_warmup,
            "n_armed_after_warmup": n_armed_after,
            "n_converted": n_converted,
            "n_empty_final": n_empty_final,
            "n_late_official": late_official,
            "n_late_any": late_any,
            "n_warmup_armed_warmup_checked_late": n_wu_arm_wu_late,
            "n_warmup_armed_post_checked_late": n_wu_arm_post_late,
            "rule_all": rule_all,
            "rule_armed_after_warmup": rule_armed_after,
            "rule_check_window": rule_check_window,
            "converted_all": conv(recs),
            "converted_armed_after_warmup": conv(after),
            "converted_check_window": conv(in_win),
            "n_late_empty_any": sum(1 for r in recs if r.get("kind") == "empty" and r["late_any"]),
            "n_late_loaded_any": sum(1 for r in recs if r.get("kind") == "loaded" and r["late_any"]),
        }

    def demand_wake_recalls(self, now: float) -> None:
        for bay, co in sorted(self.coordinators.items(), key=lambda kv: kv[0]):
            need = self.demand_n_to_recall(bay, now)
            if need <= 0:
                continue
            away = self.demand_idle_away(bay, now)
            if not away:
                continue
            home_port = None
            if co.home_vehicles:
                home_port = self.home_return_port(co.home_vehicles[0])

            def ret_key(v, hp=home_port):
                t = self.travel(v.free_port, hp) if hp else 0.0
                return (t if math.isfinite(t) else math.inf, v.name)

            away.sort(key=ret_key)
            for v in away[:need]:
                if not v.recalled:
                    self.stats.n_commanded_recalls += 1
                v.recalled = True
                ev = v.wake
                if ev is not None and not ev.triggered:
                    ev.succeed()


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
        elif self._demand_family():
            local = self.demand_lookahead_home(req.origin_bay, now)
            best_local = min(local, key=lambda v: self.assign_cost(v, req, now, False), default=None)
            best_local_cost = self.assign_cost(best_local, req, now, False) if best_local else math.inf
            # Always consider protected lender bids. A loan wins only if its
            # bid (including λ) is strictly cheaper than the best local cost.
            # This is still jurisdictional: lenders that are short do not bid,
            # and λ prefers a local vehicle unless a slack neighbour is closer.
            best_bid = None
            best_bid_cost = math.inf
            self.stats.loan_attempts += 1
            for bay, co in sorted(self.coordinators.items(), key=lambda kv: kv[0]):
                if bay == req.origin_bay:
                    continue
                # If this home is short, do not offer away vehicles to a
                # foreign CFP; they are reserved for recall.
                short = self.demand_home_is_short(bay, now)
                new_ok = self.demand_may_lend_new(bay, now)
                idle = []
                if not short:
                    idle.extend(self.demand_idle_away(bay, now))
                if new_ok:
                    idle.extend(self.demand_at_home_idle(bay, now))
                else:
                    self.stats.loans_refused_reserve += 1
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
        elif self.policy == "shared_lookahead":
            cands = [
                v
                for v in self.vehicles
                if v.reserved == 0
                and (v.currently_idle(now) or v.free_at <= now + LOOKAHEAD_S)
            ]
            chosen = min(
                cands,
                key=lambda v: (self.assign_cost(v, req, now, False), v.name),
                default=None,
            )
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
        self.stats.empty_to_pickup_s += empty
        self.stats.loaded_travel_s += loaded
        wait_free = max(0.0, veh.free_at - now)
        t_pick = now + wait_free + empty
        t_del = t_pick + LOAD_UNLOAD_S + loaded + LOAD_UNLOAD_S
        ret = 0.0
        ret_port = req.dest
        delayed_return = False
        home_return = False
        already_out = veh.loan_from is not None
        job_recall_deadline = None
        rigid_cmd_id = None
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
        elif is_loan and self._demand_stay():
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
            # Deadline is armed only when a return is commanded, not at loan start.
            if not veh.recalled:
                veh.loan_deadline = None
            ret = 0.0
            ret_port = req.dest
            job_home_port = home_port
            job_home_ret = home_ret
        elif is_loan and self.policy == "lend_demand_rigid":
            # Matched rigid: same bid/reserve/trigger as lend_demand, but
            # a completed loan delivery is followed by a mandatory empty return.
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
            ret = home_ret
            ret_port = home_port
            # Return is commanded at delivery, so the deadline is armed now.
            veh.loan_deadline = t_del + ret + LOAN_SLACK_S
            self.stats.n_commanded_recalls += 1
            self.stats.n_empty_returns_cmd += 1
            self.stats.n_recall_cmd_seq += 1
            rigid_cmd_id = self.stats.n_recall_cmd_seq
            self._log_arm_deadline(
                rigid_cmd_id, veh, now, veh.loan_deadline, "rigid",
                job_t_arrive=req.t_arrive, t_return_start=t_del,
            )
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
            if already_out and self.policy in (
                "lend_flex",
                "lend_demand",
                "lend_demand_nf",
                "lend_demand_r",
                "lend_demand_c",
                "lend_demand_pr",
            ):
                # Home recall: close the open loan at commit.
                # Only vehicles under an open loan contract reach this branch
                # (already_out). Ordinary after-delivery local jobs with
                # loan_from already cleared are not counted as contract recalls.
                old_lender = veh.loan_from
                job_recall_deadline = None
                if self._demand_stay():
                    self.stats.n_loaded_recalls += 1
                    deadline = veh.loan_deadline
                    # A deadline is armed only when an empty return has been
                    # started (or a prior command left the deadline in place).
                    # If a later home assignment interrupts that return, the
                    # command is counted once, in its final class (loaded).
                    if deadline is not None or veh.recall_cmd_id is not None:
                        job_recall_deadline = deadline
                        if veh.recall_cmd_final != "loaded":
                            if veh.recall_cmd_id is not None:
                                self.stats.n_recall_converted += 1
                            self.stats.n_deadline_cmd_loaded += 1
                            veh.recall_cmd_final = "loaded"
                        if (
                            deadline is not None
                            and t_pick > deadline + 1e-9
                            and now >= self.warmup
                        ):
                            self.stats.return_violations += 1
                            self.stats.n_late_loaded_planned += 1
                            overshoot = t_pick - deadline
                            self.stats.late_overshoots.append(overshoot)
                            self.stats.return_violation_events.append(
                                {
                                    "policy": self.policy,
                                    "kind": "loaded_recall",
                                    "vehicle": veh.name,
                                    "home": veh.home,
                                    "now": now,
                                    "t_pick": t_pick,
                                    "deadline": deadline,
                                    "overshoot_s": overshoot,
                                }
                            )
                        late_any = deadline is not None and t_pick > deadline + 1e-9
                        late_official = late_any and now >= self.warmup
                        self._log_check_deadline(
                            veh.recall_cmd_id, now, "loaded", late_any, late_official, t_pick=t_pick
                        )
                    else:
                        self.stats.n_loaded_opportunistic += 1
                elif (
                    self._demand_stay()
                    and veh.loan_deadline is not None
                    and t_pick > veh.loan_deadline + 1e-9
                    and now >= self.warmup
                ):
                    # Unreachable: demand-stay handled above. Kept only as a
                    # structural guard so official late counting cannot drop.
                    self.stats.return_violations += 1
                self.stats.outbound_loans[old_lender] = max(0, self.stats.outbound_loans[old_lender] - 1)
                opened = self.stats.loan_open[old_lender]
                start = opened.pop() if opened else now
                self.stats.loan_intervals[old_lender].append((start, now))
                veh.loan_from = None
                veh.recalled = False
                veh.loan_deadline = None
                veh.recall_cmd_id = None
                veh.recall_cmd_final = None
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
            "recall_deadline": job_recall_deadline,
            "rigid_cmd_id": rigid_cmd_id,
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
                    if self._demand_stay() and veh.loan_from is not None:
                        if not (veh.recalled or self.demand_home_is_short(veh.home, env.now)):
                            veh.wake = env.event()
                            yield veh.wake
                            continue
                        if not veh.recalled:
                            self.stats.n_commanded_recalls += 1
                        veh.recalled = True
                        self.stats.n_empty_returns_cmd += 1
                        home = self.home_return_port(veh)
                        start_port = veh.port if self.network is not None else veh.free_port
                        ret = self.travel(start_port, home)
                        if veh.loan_deadline is None:
                            travel = ret if math.isfinite(ret) else 0.0
                            veh.loan_deadline = env.now + travel + LOAN_SLACK_S
                        if veh.recall_cmd_id is None:
                            self.stats.n_recall_cmd_seq += 1
                            veh.recall_cmd_id = self.stats.n_recall_cmd_seq
                            veh.recall_cmd_final = "empty"
                            self._log_arm_deadline(
                                veh.recall_cmd_id, veh, env.now, veh.loan_deadline, "demand_stay"
                            )
                        t_ret0 = env.now
                        veh.processing = True
                        if math.isfinite(ret) and ret > 0:
                            self.stats.empty_return_s += ret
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
                        veh.processing = False
                        lender = veh.loan_from
                        if (
                            veh.loan_deadline is not None
                            and env.now > veh.loan_deadline + 1e-9
                            and env.now >= self.warmup
                        ):
                            self.stats.return_violations += 1
                            self.stats.n_late_empty_actual += 1
                            overshoot = env.now - veh.loan_deadline
                            self.stats.late_overshoots.append(overshoot)
                            self.stats.return_violation_events.append(
                                {
                                    "policy": self.policy,
                                    "kind": "demand_empty_return",
                                    "vehicle": veh.name,
                                    "home": veh.home,
                                    "now": env.now,
                                    "deadline": veh.loan_deadline,
                                    "overshoot_s": overshoot,
                                }
                            )
                        if veh.recall_cmd_id is not None and veh.recall_cmd_final == "empty":
                            late_any = (
                                veh.loan_deadline is not None
                                and env.now > veh.loan_deadline + 1e-9
                            )
                            late_official = late_any and env.now >= self.warmup
                            self._log_check_deadline(
                                veh.recall_cmd_id, env.now, "empty", late_any, late_official
                            )
                            self.stats.n_deadline_cmd_empty += 1
                        if lender is not None:
                            self.stats.outbound_loans[lender] = max(0, self.stats.outbound_loans[lender] - 1)
                            opened = self.stats.loan_open[lender]
                            start = opened.pop() if opened else t_ret0
                            self.stats.loan_intervals[lender].append((start, env.now))
                        veh.loan_from = None
                        veh.loan_deadline = None
                        veh.recalled = False
                        veh.recall_cmd_id = None
                        veh.recall_cmd_final = None
                        self.try_dispatch()
                        continue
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
                            self.stats.return_violation_events.append(
                                {
                                    "policy": self.policy,
                                    "kind": "flex_empty_return",
                                    "vehicle": veh.name,
                                    "home": veh.home,
                                    "now": env.now,
                                    "deadline": veh.loan_deadline,
                                    "overshoot_s": env.now - (veh.loan_deadline or 0),
                                    "after_warmup": env.now >= self.warmup,
                                }
                            )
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
                    dl = job.get("recall_deadline")
                    if dl is not None and env.now > dl + 1e-9 and env.now >= self.warmup:
                        self.stats.n_late_loaded_actual += 1
                    if self.hong is not None and self.hong.trainable:
                        self.hong.observe_pickup(req.rid, req.t_pickup - req.t_arrive)
                    yield env.timeout(LOAD_UNLOAD_S)
                    bw = yield from self.network.travel_to(veh, req.dest, self.layout)
                    block += bw
                    yield env.timeout(LOAD_UNLOAD_S)
                    req.t_delivery = env.now
                    if job.get("home_return") and job["ret_port"] != veh.port:
                        if job["ret"] > 0:
                            self.stats.empty_return_s += job["ret"]
                        bw = yield from self.network.travel_to(veh, job["ret_port"], self.layout)
                        block += bw
                    if job["is_loan"] and not job.get("delayed_return"):
                        if job["ret_port"] != veh.port:
                            if job["ret"] > 0:
                                self.stats.empty_return_s += job["ret"]
                            bw = yield from self.network.travel_to(veh, job["ret_port"], self.layout)
                            block += bw
                        if env.now > (veh.loan_deadline or 0):
                            if req.t_arrive >= self.warmup:
                                self.stats.return_violations += 1
                        late_any = env.now > (veh.loan_deadline or 0)
                        late_official = late_any and req.t_arrive >= self.warmup
                        if job.get("rigid_cmd_id") is not None:
                            self._log_check_deadline(
                                job["rigid_cmd_id"], env.now, "empty", late_any, late_official
                            )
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
                    dl = job.get("recall_deadline")
                    if dl is not None and env.now > dl + 1e-9 and env.now >= self.warmup:
                        self.stats.n_late_loaded_actual += 1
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
                            self.stats.empty_return_s += job["ret"]
                            yield env.timeout(job["ret"])
                            veh.busy_s += job["ret"]
                        veh.port = job["ret_port"]
                    if job["is_loan"] and not job.get("delayed_return"):
                        if env.now > (veh.loan_deadline or 0):
                            if req.t_arrive >= self.warmup:
                                self.stats.return_violations += 1
                        late_any = env.now > (veh.loan_deadline or 0)
                        late_official = late_any and req.t_arrive >= self.warmup
                        if job.get("rigid_cmd_id") is not None:
                            self._log_check_deadline(
                                job["rigid_cmd_id"], env.now, "empty", late_any, late_official
                            )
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
        try:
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
        finally:
            if self._demand_stay() and env is not None:
                self.demand_wake_recalls(env.now)
            if env is not None:
                self._hotspot_snapshot(env.now)

    def _hotspot_coop_counts(self, now: float):
        """Unpicked counts U_b and net borrowed L_b = borrowed - lent.
        Read-only; does not change assignment or travel.
        U_b: arrivals with origin in group b and t_arr <= now < t_pick
        (unassigned, or assigned but loading has not started).
        Lent by b: home in b and currently on an open loan.
        Borrowed by b: home outside b, on an open loan, and currently
        reserved for or last located in a bay of b.
        """
        a = set(HOTSPOT_A)
        b = set(HOTSPOT_B)

        def unpicked(group):
            n = 0
            for req in self.requests:
                if req.origin_bay not in group:
                    continue
                if req.t_arrive > now + 1e-9:
                    continue
                if req.t_pickup is not None and req.t_pickup <= now + 1e-9:
                    continue
                n += 1
            return n

        def port_bay(port):
            if not port or port not in self.ports:
                return None
            return self.ports[port]["bay"]

        def borrower_bay(v):
            if v.jobs:
                job = v.jobs[0]
                req = job.get("req") if isinstance(job, dict) else None
                if req is not None:
                    return req.origin_bay
            return port_bay(v.free_port or v.port)

        def net(group):
            lent = borrowed = 0
            for v in self.vehicles:
                if v.loan_from is None:
                    continue
                if v.home in group:
                    lent += 1
                elif borrower_bay(v) in group:
                    borrowed += 1
            return borrowed, lent, borrowed - lent

        bA, lA, nA = net(a)
        bB, lB, nB = net(b)
        return {
            "uA": unpicked(a),
            "uB": unpicked(b),
            "borrowedA": bA,
            "lentA": lA,
            "netA": nA,
            "borrowedB": bB,
            "lentB": lB,
            "netB": nB,
        }

    def _hotspot_snapshot(self, now: float) -> None:
        if self.request_mode not in ("hotspot", "hotspot_fixed_a", "hotspot_fixed_b"):
            return
        if self.hotspot_log and now - self.hotspot_log[-1]["t"] < 10.0 - 1e-9:
            return
        a = set(HOTSPOT_A)
        b = set(HOTSPOT_B)
        qA = qB = 0
        if self.policy in JURISDICTIONAL:
            for bay, co in self.coordinators.items():
                n = len(co.queue)
                if bay in a:
                    qA += n
                elif bay in b:
                    qB += n
        else:
            for req in self.global_queue:
                if req.origin_bay in a:
                    qA += 1
                elif req.origin_bay in b:
                    qB += 1
        rec = {"t": now, "qA": qA, "qB": qB}
        rec.update(self._hotspot_coop_counts(now))
        self.hotspot_log.append(rec)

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

    def _hotspot_summary(self, comps) -> dict:
        switch = self.hotspot_switch_s
        a, b = set(HOTSPOT_A), set(HOTSPOT_B)
        # Phase-2 hotspot is B1-B3 (shares swap at switch).
        new_hot = b
        old_hot = a
        def mean(xs):
            return sum(xs) / len(xs) if xs else float("nan")

        def pack(sel):
            picks = [r.t_pickup - r.t_arrive for r in sel if r.t_pickup is not None]
            return {
                "n": len(sel),
                "n_picked": len(picks),
                "mean_pickup_s": mean(picks),
            }

        arrived = [r for r in self.requests if self.warmup <= r.t_arrive <= self.horizon]
        pre = [r for r in arrived if r.t_arrive < switch]
        post = [r for r in arrived if r.t_arrive >= switch]
        # 60 s bins of mean pickup by pickup instant, for plotting.
        bins = []
        width = 60.0
        t0 = self.warmup
        t1 = self.horizon
        nbin = int((t1 - t0) / width)
        for i in range(nbin):
            lo, hi = t0 + i * width, t0 + (i + 1) * width
            xs = [
                r.t_pickup - r.t_arrive
                for r in comps
                if r.t_pickup is not None and lo <= r.t_pickup < hi
            ]
            qA = qB = None
            # last snapshot in the bin
            snaps = [s for s in self.hotspot_log if lo <= s["t"] < hi]
            extra = {}
            if snaps:
                s = snaps[-1]
                qA, qB = s["qA"], s["qB"]
                for k in ("uA", "uB", "netA", "netB", "borrowedA", "lentA", "borrowedB", "lentB"):
                    if k in s:
                        extra[k] = s[k]
            rec = {
                "t": lo,
                "mean_pickup_s": mean(xs) if xs else None,
                "n": len(xs),
                "qA": qA,
                "qB": qB,
            }
            rec.update(extra)
            bins.append(rec)
        # First time after the switch when the new-hotspot queue is empty.
        t_clear = None
        for s in self.hotspot_log:
            if s["t"] + 1e-9 < switch:
                continue
            if s["qB"] == 0:
                t_clear = s["t"]
                break
        coop_series = []
        for s in self.hotspot_log:
            if s["t"] > self.horizon + 1e-9:
                continue
            rec = {"t": s["t"]}
            for k in ("uA", "uB", "netA", "netB", "borrowedA", "lentA", "borrowedB", "lentB", "qA", "qB"):
                if k in s:
                    rec[k] = s[k]
            coop_series.append(rec)
        return {
            "switch_s": switch,
            "pre": pack(pre),
            "post": pack(post),
            "pre_hotA": pack([r for r in pre if r.origin_bay in old_hot]),
            "pre_hotB": pack([r for r in pre if r.origin_bay in new_hot]),
            "post_hotA": pack([r for r in post if r.origin_bay in old_hot]),
            "post_hotB": pack([r for r in post if r.origin_bay in new_hot]),
            "t_clear_new_hot_queue_s": t_clear,
            "bins": bins,
            "coop_series": coop_series,
            "n_snapshots": len(self.hotspot_log),
        }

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

        def percentile(xs, p):
            if not xs:
                return float("nan")
            ys = sorted(xs)
            k = p * (len(ys) - 1)
            f = math.floor(k)
            c = math.ceil(k)
            if f == c:
                return float(ys[int(f)])
            return float(ys[int(f)] * (c - k) + ys[int(c)] * (k - f))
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
            "p95_pickup_s": percentile(pickup, 0.95),
            "mean_delivery_s": mean(delivery),
            "p95_delivery_s": (
                sorted(delivery)[int(0.95 * (len(delivery) - 1))] if delivery else float("nan")
            ),
            "bay_util": bay_util,
            "util_balance_std": bal,
            "loan_count": self.stats.loans,
            "loan_attempts": self.stats.loan_attempts,
            "return_violations": self.stats.return_violations,
            "n_return_violation_events": len(self.stats.return_violation_events),
            "return_violation_events": self.stats.return_violation_events[:20],
            "n_commanded_recalls": self.stats.n_commanded_recalls,
            "n_loaded_recalls": self.stats.n_loaded_recalls,
            "n_empty_returns_cmd": self.stats.n_empty_returns_cmd,
            "n_late_recalls": self.stats.return_violations,
            "n_deadline_cmd_loaded": self.stats.n_deadline_cmd_loaded,
            "n_deadline_cmd_empty": self.stats.n_deadline_cmd_empty,
            "n_late_loaded_planned": self.stats.n_late_loaded_planned,
            "n_late_loaded_actual": self.stats.n_late_loaded_actual,
            "n_late_empty_actual": self.stats.n_late_empty_actual,
            "n_loaded_opportunistic": self.stats.n_loaded_opportunistic,
            "n_recall_converted": self.stats.n_recall_converted,
            "recall_window": self._summarize_deadline_window(),
            "mean_late_s": (
                sum(self.stats.late_overshoots) / len(self.stats.late_overshoots)
                if self.stats.late_overshoots
                else 0.0
            ),
            "max_late_s": max(self.stats.late_overshoots) if self.stats.late_overshoots else 0.0,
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
            "empty_to_pickup_s": self.stats.empty_to_pickup_s,
            "loaded_travel_s": self.stats.loaded_travel_s,
            "empty_return_s": self.stats.empty_return_s,
            "empty_travel_ratio": (
                (self.stats.empty_to_pickup_s + self.stats.empty_return_s) / (self.stats.empty_to_pickup_s + self.stats.loaded_travel_s + self.stats.empty_return_s)
                if (self.stats.empty_to_pickup_s + self.stats.loaded_travel_s + self.stats.empty_return_s) > 0
                else float("nan")
            ),
            "unreachable_rejected": self.stats.rejected,
            "request_mode": self.request_mode,
            "future_request_frac": self.future_request_frac,
            "hotspot": self._hotspot_summary(comps) if self.request_mode in ("hotspot", "hotspot_fixed_a", "hotspot_fixed_b") else None,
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
    requests=None,
    request_mode: str = "default",
    hotspot_switch_s: float = HOTSPOT_SWITCH_S,
    future_request_frac: float = 1.0,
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
        requests=requests,
        request_mode=request_mode,
        hotspot_switch_s=hotspot_switch_s,
        future_request_frac=future_request_frac,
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
