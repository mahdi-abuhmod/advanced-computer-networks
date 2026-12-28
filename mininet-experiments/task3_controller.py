#!/usr/bin/env python3
"""Controller-driven, bidirectional failover for a four-switch diamond."""
import logging
from dataclasses import dataclass, field
from datetime import datetime

from ryu.base import app_manager
from ryu.controller import ofp_event
from ryu.controller.handler import DEAD_DISPATCHER, MAIN_DISPATCHER, set_ev_cls
from ryu.ofproto import ofproto_v1_3 as of13


# Each pair lists the ports facing h1 and h2, respectively, on that path.
# Define the preferred primary route and the alternate backup route.
PATHS = {
    "primary": {1: (1, 2), 2: (1, 2), 4: (2, 1)},
    "backup": {1: (1, 3), 3: (1, 2), 4: (3, 1)},
}
# Map each switch port to its expected connected interface.
PEERS = {
    (1, 1): "h1-eth0", (1, 2): "s2-eth1", (1, 3): "s3-eth1",
    (2, 1): "s1-eth2", (2, 2): "s4-eth2",
    (3, 1): "s1-eth3", (3, 2): "s4-eth3",
    (4, 1): "h2-eth0", (4, 2): "s2-eth2", (4, 3): "s3-eth2",
}
COOKIE = 0xAC530003
UNKNOWN = object()  # A fresh connection may still contain rules from a prior run.


# Maintain the datapath, port states, pending updates, and faults.
@dataclass
class Switch:
    dp: object
    ports: dict = field(default_factory=dict)
    installed: object = UNKNOWN  # None means that our table entries are absent.
    pending: object = None       # (barrier xid, resulting port pair or None)
    fault: bool = False


# Run the SDN control logic using Ryu and OpenFlow 1.3.
class Task3Controller(app_manager.RyuApp):
    OFP_VERSIONS = [of13.OFP_VERSION]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.switches = {}
        self.started = False
        self.selected = UNKNOWN
        self.confirmed = UNKNOWN

    def log(self, level, message, *args):
        stamp = datetime.now().astimezone().isoformat(timespec="milliseconds")
        self.logger.log(level, "%s " + message, stamp, *args)

    # Determine whether an OpenFlow port is operational.
    def port_up(self, dp, desc):
        """Verify the actual OVS interface name before trusting its port flags."""
        name = desc.name.decode("ascii", "replace").rstrip("\x00")
        expected = "s%d-eth%d" % (dp.id, desc.port_no)
        if name != expected:
            self.log(logging.ERROR, "Port mapping mismatch: expected %s, got %s",
                     expected, name)
            return False
        return not (desc.config & of13.OFPPC_PORT_DOWN or
                    desc.state & (of13.OFPPS_LINK_DOWN | of13.OFPPS_BLOCKED))

    # Track connected switches and trigger initial flow programming.
    @set_ev_cls(ofp_event.EventOFPStateChange, [MAIN_DISPATCHER, DEAD_DISPATCHER])
    def connection(self, ev):
        dp = ev.datapath
        if dp.id not in (1, 2, 3, 4):
            return
        if ev.state == MAIN_DISPATCHER:
            switch = Switch(dp)
            self.switches[dp.id] = switch
            # Ryu 4.34 has collected all OF1.3 port descriptions before MAIN.
            for number, desc in list(dp.ports.items()):
                if (dp.id, number) in PEERS:
                    switch.ports[number] = self.port_up(dp, desc)
            self.log(logging.INFO, "Switch connected: s%d, usable ports %s", dp.id,
                     sorted(n for n, up in switch.ports.items() if up))
            self.started |= len(self.switches) == 4
        elif dp.id in self.switches and self.switches[dp.id].dp is dp:
            del self.switches[dp.id]
            self.log(logging.WARNING, "Switch disconnected: s%d", dp.id)
        else:
            return  # A delayed disconnect from an older session.
        self.confirmed = UNKNOWN
        self.reconcile()

    # Detect link failure/recovery using OpenFlow PortStatus events.
    @set_ev_cls(ofp_event.EventOFPPortStatus, MAIN_DISPATCHER)
    def port_status(self, ev):
        msg = ev.msg
        dp, desc = msg.datapath, msg.desc
        switch = self.switches.get(dp.id)
        peer = PEERS.get((dp.id, desc.port_no))
        if not switch or switch.dp is not dp or peer is None:
            return
        if msg.reason not in (of13.OFPPR_ADD, of13.OFPPR_MODIFY, of13.OFPPR_DELETE):
            return
        up = msg.reason != of13.OFPPR_DELETE and self.port_up(dp, desc)
        if switch.ports.get(desc.port_no) == up:
            return
        switch.ports[desc.port_no] = up
        self.log(logging.INFO if up else logging.WARNING,
                 "PortStatus %s: s%d-eth%d -- %s (reason=%d config=%#x state=%#x)",
                 "UP" if up else "DOWN", dp.id, desc.port_no, peer,
                 msg.reason, desc.config, desc.state)
        self.reconcile()

    # Prefer the primary route; fail over when its required ports are down.
    def choose_path(self):
        if self.started:
            for name, route in PATHS.items():
                if all(d in self.switches and not self.switches[d].fault and
                       all(self.switches[d].ports.get(p) for p in pair)
                       for d, pair in route.items()):
                    return name
        return None

    # Delete stale flows or install bidirectional forwarding rules.
    def program(self, switch, pair):
        """Fence removal and installation in separate OpenFlow batches."""
        dp = switch.dp
        p = dp.ofproto_parser
        if pair is None:
            dp.send_msg(p.OFPFlowMod(
                datapath=dp, cookie=COOKIE, cookie_mask=0xffffffffffffffff,
                table_id=0, command=of13.OFPFC_DELETE, out_port=of13.OFPP_ANY,
                out_group=of13.OFPG_ANY, match=p.OFPMatch()))
        else:
            # Only the chosen pair can forward. Even ARP broadcasts have one exit.
            for ingress, egress in (pair, pair[::-1]):
                actions = [p.OFPActionOutput(egress)]
                inst = [p.OFPInstructionActions(of13.OFPIT_APPLY_ACTIONS, actions)]
                dp.send_msg(p.OFPFlowMod(
                    datapath=dp, cookie=COOKIE, table_id=0, priority=100,
                    command=of13.OFPFC_ADD, match=p.OFPMatch(in_port=ingress),
                    instructions=inst))
        barrier = p.OFPBarrierRequest(dp)
        dp.set_xid(barrier)
        switch.pending = (barrier.xid, pair)
        dp.send_msg(barrier)

    # Apply the chosen path and wait for confirmed switch updates.
    def reconcile(self):
        name = self.choose_path()
        route = PATHS.get(name, {})
        if self.selected != name:
            self.log(logging.INFO, "Path selected: %s", name or "none")
            self.selected = name
            self.confirmed = UNKNOWN

        converged = True
        for dpid, switch in self.switches.items():
            pair = route.get(dpid)
            if switch.fault or switch.pending:
                converged = False
            elif switch.installed != pair:
                converged = False
                # Clear any previous pair before installing the latest selection.
                self.program(switch, pair if switch.installed is None else None)
        if converged and self.started and self.confirmed != name:
            self.confirmed = name
            self.log(logging.INFO, "Forwarding update confirmed by barriers: %s",
                     name or "no usable path")

    # A barrier reply confirms that a switch processed the update batch.
    @set_ev_cls(ofp_event.EventOFPBarrierReply, MAIN_DISPATCHER)
    def barrier_reply(self, ev):
        dp = ev.msg.datapath
        switch = self.switches.get(dp.id)
        if (switch and switch.dp is dp and switch.pending and
                switch.pending[0] == ev.msg.xid):
            switch.installed = switch.pending[1]
            switch.pending = None
            self.reconcile()  # A port event may have changed the target meanwhile.

    # Mark switches faulty when an OpenFlow error is reported.
    @set_ev_cls(ofp_event.EventOFPErrorMsg, MAIN_DISPATCHER)
    def openflow_error(self, ev):
        msg = ev.msg
        switch = self.switches.get(msg.datapath.id)
        if switch and switch.dp is msg.datapath:
            switch.fault = True
            self.confirmed = UNKNOWN
            self.log(logging.ERROR, "OpenFlow error on s%d: xid=%#x type=%d code=%d. "
                     "Inspect OVS and reconnect the switch after correcting the error.",
                     msg.datapath.id, msg.xid, msg.type, msg.code)
            self.reconcile()


if __name__ == "__main__":
    import os
    import sys
    os.execvp("ryu-manager", ["ryu-manager"] + sys.argv[1:] + [os.path.abspath(__file__)])
