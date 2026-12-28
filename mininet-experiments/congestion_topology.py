from mininet.topo import Topo

class CongestionTopo(Topo):
    def build(self):
        # Create three hosts
        h1 = self.addHost('h1')
        h2 = self.addHost('h2')
        h3 = self.addHost('h3')

        # Create two switches
        s1 = self.addSwitch('s1')
        s2 = self.addSwitch('s2')

        # Connect hosts to switches
        self.addLink(h1, s1)
        self.addLink(h2, s1)
        self.addLink(h3, s2)

        # Configure the 10 Mb/s bottleneck
        self.addLink(
            s1, s2,
            bw=10,
            use_htb=True
        )

# Register the custom topology
topos = {
    'congestion': lambda: CongestionTopo()
}
