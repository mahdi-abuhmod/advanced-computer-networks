#!/usr/bin/env python3
"""Two explicitly wired branches for the Task 3 OpenFlow experiment."""
from mininet.topo import Topo


# Define a four-switch Mininet topology with two redundant paths.
class RedundantTopo(Topo):
    def build(self):
        # Create two hosts with fixed IPv4 and MAC addresses.
        self.addHost("h1", ip="10.0.0.1/24", mac="00:00:00:00:00:01")
        self.addHost("h2", ip="10.0.0.2/24", mac="00:00:00:00:00:02")
        # Create four OpenFlow 1.3 switches with unique datapath IDs.
        for number in range(1, 5):
            self.addSwitch("s%d" % number, dpid="%016x" % number,
                           protocols="OpenFlow13", failMode="secure",
                           inband=False, stp=False)

        # (node, port, peer, peer port). Host interfaces start at port zero.
        # Primary: h1 -> s1 -> s2 -> s4 -> h2
        # Backup:  h1 -> s1 -> s3 -> s4 -> h2
        # Preserve fixed port numbers for controller flow rules.
        wiring = [
            ("h1", 0, "s1", 1),
            ("s1", 2, "s2", 1),
            ("s2", 2, "s4", 2),
            ("s1", 3, "s3", 1),
            ("s3", 2, "s4", 3),
            ("s4", 1, "h2", 0),
        ]
        # Install each link and verify the assigned switch ports.
        for node, port, peer, peer_port in wiring:
            self.addLink(node, peer, port1=port, port2=peer_port)
            if self.port(node, peer) != (port, peer_port):
                raise ValueError("Unexpected port assignment on %s--%s" % (node, peer))


# Register the topology for loading through Mininet.
topos = {"redundant": RedundantTopo}


# Run Mininet directly with an external Ryu SDN controller.
def main():
    from mininet.cli import CLI
    from mininet.log import setLogLevel
    from mininet.net import Mininet
    from mininet.node import OVSSwitch, RemoteController

    setLogLevel("info")
    # Build an Open vSwitch network without a default controller.
    net = Mininet(topo=RedundantTopo(), switch=OVSSwitch, controller=None,
                  build=False)
    try:
        # Connect to the Ryu controller on local TCP port 6653.
        net.addController("c0", controller=RemoteController, ip="127.0.0.1",
                          port=6653)
        # Start the network and open the interactive Mininet CLI.
        net.build()
        net.start()
        CLI(net)
    finally:
        # Always release Mininet resources when the CLI exits.
        net.stop()


if __name__ == "__main__":
    main()
